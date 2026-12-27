/** Where FastAPI runs. Only the server uses this: the browser calls /backend, which next.config.ts forwards. */
export const API = process.env.API_URL ?? "http://localhost:8000";
