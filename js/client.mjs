/** Call the RowPlan Python handler from a Fetch-compatible JavaScript runtime. */
export async function runRowPlan(endpoint, plan, inputs, { headers = {}, signal } = {}) {
  return post(endpoint, { plan, inputs }, headers, signal);
}

export async function runCompute(endpoint, code, data, { headers = {}, signal } = {}) {
  return post(endpoint, { code, data }, headers, signal);
}

async function post(endpoint, payload, headers, signal) {
  const requestHeaders = new Headers(headers);
  requestHeaders.set("content-type", "application/json");
  const response = await fetch(endpoint, {
    method: "POST",
    headers: requestHeaders,
    body: JSON.stringify(payload),
    redirect: "error",
    signal,
  });
  const result = await response.json();
  if (!response.ok || !result.ok) {
    const error = new Error(result.error?.message ?? `RowPlan returned HTTP ${response.status}`);
    error.code = result.error?.code;
    error.path = result.error?.path;
    throw error;
  }
  return result.value;
}
