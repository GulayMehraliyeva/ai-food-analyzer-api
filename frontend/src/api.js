// Thin client for the FastAPI backend. Every error becomes an ApiError with a message safe to show.

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(message, { status = 0, code = "NETWORK_ERROR", details = [] } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request(path, { method = "GET", token, json, form, signal } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form; // the browser sets the multipart boundary itself
  }

  let response;
  try {
    response = await fetch(`${BASE}${path}`, { method, headers, body, signal });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Cannot reach the server. Check that the backend is running and try again.");
  }
  return response;
}

async function parse(response) {
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    /* not JSON */
  }
  if (response.ok && payload?.success) return payload;
  const error = payload?.error;
  throw new ApiError(error?.message || `The server answered with HTTP ${response.status}.`, {
    status: response.status,
    code: error?.code || "HTTP_ERROR",
    details: error?.details || [],
  });
}

export async function getHealth() {
  return parse(await request("/health"));
}

export async function analyzeMeal(token, file, { title, mealType, notes, totalWeight, plateDiameter, portionSize, knownIngredients } = {}) {
  const form = new FormData();
  form.append("image", file);
  if (title) form.append("title", title);
  if (mealType) form.append("mealType", mealType);
  if (notes) form.append("notes", notes);
  if (totalWeight) form.append("totalWeight", totalWeight);
  if (plateDiameter) form.append("plateDiameter", plateDiameter);
  if (portionSize) form.append("portionSize", portionSize);
  if (knownIngredients) form.append("knownIngredients", knownIngredients);
  return (await parse(await request("/analyze", { method: "POST", token, form }))).data;
}

export async function listMeals(token, { page = 1, perPage = 10, search, mealType, status, start, end, ownerId, signal } = {}) {
  const query=new URLSearchParams({page,perPage,sort:"-eatenAt"});
  for(const [key,value] of Object.entries({search,mealType,status,start,end,ownerId})) if(value) query.set(key,value);
  const payload = await parse(await request(`/meals?${query}`, { token, signal }));
  return { meals: payload.data, meta: payload.meta };
}

export async function updateMeal(token, id, body) {
  return (await parse(await request(`/meals/${id}`, { method: "PUT", token, json: body }))).data;
}

export async function deleteMeal(token, id) {
  await parse(await request(`/meals/${id}`, { method: "DELETE", token }));
}

/** Download the stored photo (it needs the Authorization header, so an <img src> cannot be used). */
export async function fetchMealImage(token, id, signal) {
  const response = await request(`/meals/${id}/image`, { token, signal });
  if (!response.ok) throw new ApiError("No photo available.", { status: response.status, code: "IMAGE_NOT_FOUND" });
  return URL.createObjectURL(await response.blob());
}

export async function signIn(email,password) {
  return (await parse(await request('/auth/login',{method:'POST',json:{email,password}}))).data;
}
export async function signUp(name,email,password) {
  return (await parse(await request('/auth/register',{method:'POST',json:{name,email,password}}))).data;
}
export async function getAccount(token) {
  return (await parse(await request('/auth/me',{token}))).data;
}
export async function getMonitoring(token) {
  return (await parse(await request('/monitoring',{token}))).data;
}

export async function getSummary(token,start,end) {
  return (await parse(await request(`/meals/summary?${new URLSearchParams({start,end})}`,{token}))).data;
}

export async function getAdminOverview(token) {
  return (await parse(await request('/admin/overview', {token}))).data;
}
export async function listAdminUsers(token, {page=1, perPage=10, search='', status='all'}={}) {
  const payload = await parse(await request(`/admin/users?${new URLSearchParams({page,perPage,search,status})}`, {token}));
  return {users: payload.data, meta: payload.meta};
}
export async function setAdminUserStatus(token, id, isActive) {
  return (await parse(await request(`/admin/users/${encodeURIComponent(id)}/status`, {method:'PATCH',token,json:{isActive}}))).data;
}
