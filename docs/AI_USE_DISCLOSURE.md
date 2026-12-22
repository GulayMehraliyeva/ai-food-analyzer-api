# AI-use disclosure — AI Food Analyzer

Draft for team review and final submission. The team is responsible for the implementation, evidence and claims made in the presentation.

| AI tool | Where it was used | How output was checked |
| --- | --- | --- |
| ChatGPT | Backend/frontend development assistance, USDA matching, authentication, monitoring, tests, configuration and documentation; final hosted-model cleanup and dedicated administration panel. | Source inspection, offline regression tests and local live tests by the team. Verify the final diffs, live results and benchmark before submission. |
| Claude | Initial remote Gemma notebook/server and provider implementation. | Integration reviewed and tested against simulated responses; the obsolete notebook hosting code was removed from the final deployment. |
| Gemma 4 (runtime) | Food recognition, estimated portions, confidence and fallback nutrition; optional semantic USDA candidate selection. Earlier experiments used Gemma E4B in Kaggle/Colab; the final configuration uses hosted Gemma 4 26B A4B IT via Google's API. | Schema/range validation, compatible candidate checks, source metadata, deterministic calculations, controlled failures and offline regression tests. Team must verify actual model logs, measured test-set results and individual predictions. |
| Gemini (earlier prototype) | Earlier hosted image recognition experiments and integration interface. | Earlier live tests and failure observations informed the final setup. The current Google API transport is named `gemini`, but its configured model is Gemma. |

No model was trained from scratch. USDA-backed and AI-estimated nutritional values are labelled separately. Portion weights and model confidence are estimates, not physical measurements or calibrated probabilities. The team must verify the final list of AI tools, contributions, actual test evidence and live demo behavior before submitting this one-page disclosure.
