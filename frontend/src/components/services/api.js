
import axios from "axios";

const API = axios.create({ baseURL: "/api", withCredentials: true });

// Feature 12: code runs as a queued job.
// submitRun -> poll getRun until the status is final -> (optional) cancelRun
export const submitRun = async (language, sourceCode, stdin) => {
  const response = await API.post("/jobs", { language, sourceCode, stdin });
  return response.data;
};

export const getRun = async (jobId) => {
  const response = await API.get(`/jobs/${jobId}`);
  return response.data;
};

export const cancelRun = async (jobId) => {
  const response = await API.post(`/jobs/${jobId}/cancel`);
  return response.data;
};

// Feature 26: ask AI why a run failed (only the asker sees the answer)
export const explainError = async (slug, { language, code, output }) => {
  const response = await API.post(`/rooms/${encodeURIComponent(slug)}/explain`, { language, code, output });
  return response.data;
};
