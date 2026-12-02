import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "stark_session";
const CSRF_COOKIE = "stark_csrf";
const AUTH_PAGES = ["/login", "/register"];
const PROTECTED_PREFIXES = ["/projects", "/system"];

export function middleware(request: NextRequest) {
  const { pathname, searchParams } = request.nextUrl;
  const hasSessionCookie = Boolean(request.cookies.get(SESSION_COOKIE)?.value);

  if (pathname === "/") {
    const target = hasSessionCookie ? "/projects" : "/login";
    return NextResponse.redirect(new URL(target, request.url));
  }

  if (AUTH_PAGES.some((route) => pathname === route || pathname.startsWith(`${route}/`))) {
    if (searchParams.get("session") === "expired") {
      const response = NextResponse.next();
      response.cookies.delete(SESSION_COOKIE);
      response.cookies.delete(CSRF_COOKIE);
      return response;
    }
    if (hasSessionCookie) {
      return NextResponse.redirect(new URL("/projects", request.url));
    }
    return NextResponse.next();
  }

  if (
    PROTECTED_PREFIXES.some(
      (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)
    )
  ) {
    if (!hasSessionCookie) {
      const loginUrl = new URL("/login", request.url);
      loginUrl.searchParams.set("next", pathname);
      return NextResponse.redirect(loginUrl);
    }
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/", "/login", "/register", "/projects/:path*", "/system/:path*"],
};
