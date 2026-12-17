async function proxy(request: Request, context: RouteContext<"/api/[...path]">) {
  const { path } = await context.params;
  const base = process.env.INVOICEFLOW_API ?? "http://127.0.0.1:8000";
  const url = new URL("/api/" + path.map(encodeURIComponent).join("/"), base);
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);

  try {
    const options: RequestInit & { duplex?: "half" } = {
      method: request.method,
      headers,
      cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(90_000)]),
    };
    if (request.body) {
      options.body = request.body;
      options.duplex = "half";
    }
    const upstream = await fetch(url, options);
    const outgoing = new Headers();
    for (const header of ["content-type", "content-disposition", "cache-control"]) {
      const value = upstream.headers.get(header);
      if (value) outgoing.set(header, value);
    }
    return new Response(upstream.body, { status: upstream.status, headers: outgoing });
  } catch {
    return Response.json({ detail: "api_unavailable" }, { status: 503 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
