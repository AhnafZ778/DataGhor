import { timingSafeEqual } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";

// Both sites share a private classroom entrance. Account sessions remain separate.
export function proxy(request: NextRequest) {
  const password = process.env.CLASSROOM_PASSWORD;
  if (!password) {
    return process.env.NEXT_PUBLIC_CLASSROOM === "1"
      ? new NextResponse("Classroom access is not configured.", { status: 503 })
      : NextResponse.next();
  }
  const expected = Buffer.from("Basic " + Buffer.from("demo:" + password).toString("base64"));
  const supplied = Buffer.from(request.headers.get("authorization") ?? "");
  if (supplied.length !== expected.length || !timingSafeEqual(supplied, expected)) {
    return new NextResponse("Classroom sign-in required.", {
      status: 401,
      headers: { "WWW-Authenticate": 'Basic realm="DataGhor classroom"', "Cache-Control": "no-store" },
    });
  }
  return NextResponse.next();
}
