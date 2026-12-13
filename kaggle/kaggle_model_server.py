"""Model server for the AI Food Analyzer, run in a Kaggle notebook on a GPU.

Two Kaggle Models are used:
  * Gemma 4 (google/gemma-4): reads the photo and answers with ingredients, grams and confidence as JSON.
    The server prefers the E4B instruction model and falls back to 12B (see MODEL_PREFERENCE).
  * AIY food classifier (google/aiy, optional): a MobileNet that recognises 2023 dishes. Its dish name is passed to
    Gemma as a hint, only when it is confident. If the model is not attached, the hint is simply skipped.

Endpoints:
    GET  /health    -> {"status": "ok", "model": "...", "dishClassifier": true|false}
    POST /generate  -> {"image": "<base64>", "mime": "image/jpeg", "prompt": "..."}  =>  {"text": "<json>", "dishHint": "..."|null}
Every call except /health needs the header  Authorization: Bearer <MODEL_SERVER_TOKEN>.

Environment variables:
    MODEL_SERVER_TOKEN   required, 16+ characters (put the same value in the app's .env as KAGGLE_MODEL_TOKEN)
    MODEL_PATH           optional: force a model folder or Hugging Face id
    MODEL_PREFERENCE     optional, default "e4b,12b": which Gemma 4 size to use first among attached models
    LOAD_4BIT            optional, "1"/"0". Default: on for 12B and larger (fits one T4), off for E4B
    MAX_NEW_TOKENS       optional, default 900
"""

import base64
import io
import json
import os
import re
import secrets
import time
from pathlib import Path

HF_FALLBACK = "google/gemma-4-E4B-it"
LABELMAP_URL = "https://www.gstatic.com/aihub/tfhub/labelmaps/aiy_food_V1_labelmap.csv"
HINT_MIN_PROB = 0.45        # below this the dish classifier is ignored
MAX_SIDE = 896              # larger photos are shrunk: faster, and enough for food recognition


# ----------------------------------------------------------------------------
# Pure helpers (no GPU libraries needed; unit-tested)
# ----------------------------------------------------------------------------

def extract_json(text: str) -> str:
    """Return the first complete {...} object in the model output (it may add prose, code fences or <think> text)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    if start < 0:
        return text.strip()
    depth, in_string, escaped = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start:i + 1]
                try:
                    json.loads(candidate)
                    return candidate
                except ValueError:
                    break
    return text[start:].strip()


def pick_model_dir(config_dirs, preferences=("12b", "e4b")):
    """Choose the Gemma 4 instruction model folder to load from the attached Kaggle models.

    Only plain "gemma-4-<size>-it" folders count (no qat / assistant / mobile variants). The first size in
    `preferences` that is attached wins; None when nothing matches.
    """
    cleaned = []
    for directory in config_dirs:
        name = str(directory).lower().replace("_", "-")
        if any(bad in name for bad in ("qat", "assistant", "mobile", "unquantized")):
            continue
        cleaned.append((name, str(directory)))
    for size in preferences:
        for name, directory in sorted(cleaned):
            if f"gemma-4-{size.strip().lower()}-it" in name:
                return directory
    return None


def wants_4bit(model_path: str, setting: str | None = None) -> bool:
    """4-bit loading keeps the 12B model on one 16 GB T4. E4B is loaded in 16-bit."""
    if setting in ("1", "true", "yes"):
        return True
    if setting in ("0", "false", "no"):
        return False
    name = model_path.lower()
    return any(tag in name for tag in ("12b", "26b", "31b"))


def parse_labelmap(text: str) -> list[str]:
    """One label per line (the AIY food label map is a CSV with a header row)."""
    labels = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        labels.append(line.split(",", 1)[-1].strip().strip('"') if "," in line else line)
    if labels and labels[0].lower() in ("name", "label", "dish", "_background", "background"):
        labels = labels[1:] if labels[0].lower() in ("name", "label", "dish") else labels
    return labels


def best_label(probabilities, labels, minimum=HINT_MIN_PROB):
    """Top-1 label with its probability, or None when unsure, or when it is the background class."""
    if not len(probabilities) or not labels:
        return None
    best = max(range(len(probabilities)), key=lambda i: probabilities[i])
    probability = float(probabilities[best])
    if best >= len(labels) or probability < minimum:
        return None
    label = labels[best]
    if label.strip("_ ").lower() == "background":
        return None
    return label, probability


def build_prompt(prompt: str, hint) -> str:
    """Add the dish classifier's guess to the prompt, clearly marked as optional."""
    if not hint:
        return prompt
    label, probability = hint
    return (
        f"{prompt}\n\nA separate food classifier thinks the dish may be \"{label}\" "
        f"({probability:.0%} sure). Use this only if it matches what you actually see; "
        "the photo may show several foods, so list every visible ingredient."
    )


def check_token(expected: str, authorization: str | None) -> bool:
    if not expected or len(expected) < 16:
        return False
    return bool(authorization) and secrets.compare_digest(authorization, f"Bearer {expected}")


# ----------------------------------------------------------------------------
# Model loading and serving (needs a GPU and the Kaggle libraries)
# ----------------------------------------------------------------------------

def find_model_path() -> str:
    explicit = os.environ.get("MODEL_PATH")
    if explicit:
        return explicit
    root = Path("/kaggle/input")
    if root.exists():
        configs = [p.parent for p in root.rglob("config.json")]
        chosen = pick_model_dir(configs, tuple(os.environ.get("MODEL_PREFERENCE", "e4b,12b").split(",")))
        if chosen:
            return chosen
    return HF_FALLBACK


class DishClassifier:
    """Kaggle google/aiy food model (TFLite). Optional: when anything is missing, hints are switched off."""

    def __init__(self):
        self.interpreter = None
        self.labels: list[str] = []
        self.size = 224
        try:
            self._load()
            print(f"Dish classifier ready ({len(self.labels)} labels).", flush=True)
        except Exception as exc:          # hint is optional
            self.interpreter = None
            print(f"Dish classifier not available, continuing without hints: {type(exc).__name__}: {exc}", flush=True)

    def _load(self):
        root = Path("/kaggle/input")
        files = [p for p in root.rglob("*.tflite") if "aiy" in str(p).lower() and "food" in str(p).lower()]
        if not files:
            raise FileNotFoundError("no AIY food .tflite attached")
        try:
            from ai_edge_litert.interpreter import Interpreter
        except ImportError:
            try:
                from tflite_runtime.interpreter import Interpreter
            except ImportError:
                from tensorflow.lite.python.interpreter import Interpreter
        self.interpreter = Interpreter(model_path=str(files[0]))
        self.interpreter.allocate_tensors()
        self.input = self.interpreter.get_input_details()[0]
        self.output = self.interpreter.get_output_details()[0]
        self.size = int(self.input["shape"][1])
        labelmaps = list(files[0].parent.glob("*label*"))
        if labelmaps:
            text = labelmaps[0].read_text()
        else:
            import urllib.request
            text = urllib.request.urlopen(LABELMAP_URL, timeout=20).read().decode("utf-8")
        self.labels = parse_labelmap(text)

    def classify(self, image):
        if self.interpreter is None:
            return None
        import numpy as np

        resized = image.resize((self.size, self.size))
        data = np.asarray(resized)
        if self.input["dtype"] == np.uint8:
            tensor = data.astype(np.uint8)
        else:
            tensor = ((data.astype(np.float32) - 127.5) / 127.5)
        self.interpreter.set_tensor(self.input["index"], tensor[None, ...])
        self.interpreter.invoke()
        raw = self.interpreter.get_tensor(self.output["index"])[0]
        scale, zero = self.output.get("quantization", (0.0, 0))
        probabilities = (raw.astype(np.float32) - zero) * scale if scale else raw.astype(np.float32)
        return best_label(probabilities.tolist(), self.labels)


def create_app():
    import asyncio

    import torch
    from fastapi import FastAPI, Header, HTTPException
    from PIL import Image
    from pydantic import BaseModel
    from transformers import AutoProcessor

    try:
        from transformers import AutoModelForMultimodalLM as ModelClass      # Gemma 4
    except ImportError:
        from transformers import AutoModelForImageTextToText as ModelClass   # Qwen-VL based models

    token = os.environ.get("MODEL_SERVER_TOKEN", "")
    max_new_tokens = int(os.environ.get("MAX_NEW_TOKENS", "900"))
    model_path = find_model_path()
    print(f"Loading {model_path} ...", flush=True)
    processor = AutoProcessor.from_pretrained(model_path)
    kwargs = {"device_map": "auto"}
    if wants_4bit(model_path, os.environ.get("LOAD_4BIT")):
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4"
        )
        print("Loading in 4-bit.", flush=True)
    else:
        kwargs["torch_dtype"] = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    model = ModelClass.from_pretrained(model_path, **kwargs)
    model.eval()
    classifier = DishClassifier()
    print("Model ready.", flush=True)

    app = FastAPI(title="Food model server")
    lock = asyncio.Lock()          # one photo at a time on the GPU

    class GenerateRequest(BaseModel):
        image: str
        mime: str = "image/jpeg"
        prompt: str

    def run_model(image, prompt):
        content = [{"type": "text", "text": prompt}]
        if image is not None:
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            content.insert(0, {"type": "image", "image": image})
        messages = [{"role": "user", "content": content}]
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            enable_thinking=False,      # no hidden reasoning: much faster, JSON only
        ).to(model.device)
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=min(max_new_tokens, 180) if image is None else max_new_tokens, do_sample=False)
        new_tokens = output[0][inputs["input_ids"].shape[-1]:]
        return processor.decode(new_tokens, skip_special_tokens=True)

    @app.get("/health")
    async def health():
        return {"status": "ok", "model": model_path, "dishClassifier": classifier.interpreter is not None}

    @app.post("/generate")
    async def generate(request: GenerateRequest, authorization: str | None = Header(default=None)):
        if not token or len(token) < 16:
            raise HTTPException(500, "MODEL_SERVER_TOKEN must be set (16+ characters)")
        if not check_token(token, authorization):
            raise HTTPException(401, "Invalid token")
        if len(request.image) > 7_000_000 or len(request.prompt) > 24000:
            raise HTTPException(413, "Request too large")
        try:
            image = Image.open(io.BytesIO(base64.b64decode(request.image, validate=True))).convert("RGB")
        except Exception:
            raise HTTPException(400, "Image could not be decoded")
        async with lock:
            started = time.monotonic()
            try:
                hint = await asyncio.to_thread(classifier.classify, image)
            except Exception as exc:
                print(f"dish classifier failed: {type(exc).__name__}: {exc}", flush=True)
                hint = None
            text = await asyncio.to_thread(run_model, image, build_prompt(request.prompt, hint))
            print(f"hint={hint} generated {len(text)} chars in {time.monotonic() - started:.1f}s", flush=True)
        return {"text": extract_json(text), "dishHint": hint[0] if hint else None}

    class MatchRequest(BaseModel):
        prompt: str

    @app.post("/match")
    async def match(request: MatchRequest, authorization: str | None = Header(default=None)):
        if not check_token(token, authorization):
            raise HTTPException(401, "Invalid token")
        if len(request.prompt) > 24000:
            raise HTTPException(413, "Prompt too large")
        async with lock:
            text = await asyncio.to_thread(run_model, None, request.prompt)
        return {"text": extract_json(text)}

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8001")))
