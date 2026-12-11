import { NextResponse, type NextRequest } from "next/server";

export function proxy(request: NextRequest) {
  const host = request.headers.get("host")?.toLowerCase();
  const port = process.env.CRITICALCARE_WEB_PORT ?? "3000";
  if (host !== `127.0.0.1:${port}` && host !== `localhost:${port}`) {
    return NextResponse.json({ detail: "This dashboard is available on localhost." }, { status: 400 });
  }
  return NextResponse.next();
}

export const config = { matcher: ["/", "/backend/:path*"] };
