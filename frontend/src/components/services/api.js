
import axios from "axios";

const API = axios.create({ baseURL: "/api", withCredentials: true });

// Feature 12: code runs as a queued job.
// submitRun -> poll getRun until the status is final -> (optional) cancelRun
// Feature 13f: `where` ({ roomSlug, fileName }) puts the run in that room's activity feed
export const submitRun = async (language, sourceCode, stdin, where = {}) => {
  const response = await API.post("/jobs", { language, sourceCode, stdin, ...where });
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
