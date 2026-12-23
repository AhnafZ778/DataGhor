import { NextRequest, NextResponse } from "next/server";

import { addDemoCustomer } from "@/lib/selection";
import { DEMO_CUSTOMER_COUNT } from "@/lib/fixtures";
import { customerById, deliveriesFor, directory, ordersFor } from "@/lib/db";
import {
  connectStore, disconnectStore, manual, pairingStatus, staffExport, consent, dashboard, download, entitlement, IntegrationError, isConnected, linkCustomer,
  permissions, promotionalInbox, promotionalMessage, protect, readCustomerNotice, requestRight, rights, send, syncState,
} from "@/lib/dataghor";
import { permittedOrigin, previewCookie, previewCustomer, previewSeconds, previewToken } from "@/lib/security";

import { freshCustomer, walkthrough, walkthroughReadiness } from "@/lib/walkthrough";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ path?: string[] }> };
const uuid = /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i;
const purposes = ["identity_check", "home_delivery", "promo_sms"];

function json(data: unknown, status = 200) {
  return NextResponse.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

function fixtureId(value?: string) {
  if (!value || !/^\d{1,4}$/.test(value) || Number(value) < 1 || Number(value) > (manual ? 9999 : DEMO_CUSTOMER_COUNT)) {
    throw new IntegrationError(404, "Customer could not be found.");
  }
  return Number(value);
}

function customerSession(req: NextRequest) {
  const id = previewCustomer(req.cookies.get(previewCookie)?.value);
  if (!id) throw new IntegrationError(401, "Open a customer preview to see their privacy settings.");
  return id;
}

function requirePreview(req: NextRequest, expected?: string | null) {
  const id = customerSession(req);
  if (expected !== String(id)) throw new IntegrationError(409, "This customer preview changed. Open the customer again.");
  return id;
}

async function profile(id: number) {
  const [customer, orders, deliveries] = await Promise.all([customerById(id), ordersFor(id), deliveriesFor(id)]);
  if (!customer) throw new IntegrationError(404, "Customer could not be found.");
  return { customer, orders, deliveries };
}

async function privacy(id: number) {
  const [customer, permissionState, requests, inbox] = await Promise.all([
    customerById(id),
    permissions(id).then((settings) => ({ settings, permissionsPaused: false })).catch((error: unknown) => {
      if (error instanceof IntegrationError && error.status === 409) return { settings: [], permissionsPaused: true };
      throw error;
    }),
    rights(id),
    promotionalInbox(id),
  ]);
  return { customer: customer ? { id, name: customer.name, city: customer.city, email: customer.email } : null, ...permissionState, requests, inbox };
}

function fail(error: unknown) {
  if (error instanceof IntegrationError) return json({ error: error.message }, error.status);
  if (error instanceof SyntaxError) return json({ error: "The request could not be read." }, 400);
  console.error("Helper request error", error instanceof Error ? error.name : "unrecognized");
  return json({ error: "The helper could not complete the request." }, 500);
}

export async function GET(req: NextRequest, context: Context) {
  try {
    const parts = (await context.params).path ?? [];
    const [area, id, action] = parts;
    if (area === "customers" && parts.length === 1) {
      const term = req.nextUrl.searchParams.get("q")?.trim().slice(0, 100) || "";
      const requested = Math.max(1, Number.parseInt(req.nextUrl.searchParams.get("page") || "1", 10) || 1);
      return json(await directory(term, requested, req.nextUrl.searchParams.get("linked")==="1"));
    }
    if (area === "connection" && parts.length === 1) {
      const pairing = manual ? await pairingStatus() : null;
      return json({ online: pairing ? pairing.state === "connected" : await isConnected(), dashboard, entitlement,
        pairing: pairing && {...pairing, source:process.env.PADMA_SOURCE_KIND || null} });
    }
    if (manual && !(await isConnected(true))) return json({ error:"Connect Padma Market on the Customers page first." }, 403);
    if (area === "customers" && id && parts.length === 2) return json(await profile(fixtureId(id)));
    if (area === "walkthrough" && id === "readiness" && parts.length === 2) return json(await walkthroughReadiness());
    if (area === "walkthrough" && id === "fresh" && parts.length === 2) {
      const except = req.nextUrl.searchParams.get("except");
      return json({ id: await freshCustomer(except ? fixtureId(except) : null) });
    }
    if (area === "walkthrough" && id && parts.length === 2) {
      const state = await walkthrough(fixtureId(id));
      return state ? json(state) : json({ error: "Customer could not be found." }, 404);
    }
    if (area === "deliveries" && parts.length === 1) return json(await deliveriesFor());
    if (area === "privacy" && parts.length === 1) return json(await privacy(req.nextUrl.searchParams.has("customer")
      ? requirePreview(req, req.nextUrl.searchParams.get("customer")) : customerSession(req)));
    if (area === "exports" && id && uuid.test(id) && (action === "pdf" || action === "json") && parts.length === 3) {
      return await download(requirePreview(req, req.nextUrl.searchParams.get("customer")), id, action);
    }
    return json({ error: "This helper route does not exist." }, 404);
  } catch (error) { return fail(error); }
}

export async function POST(req: NextRequest, context: Context) {
  try {
    if (!permittedOrigin(req)) return json({ error: "Open this request from Padma Market." }, 403);
    const parts = (await context.params).path ?? [];
    const [area, id, action] = parts;
    if (manual && area === "connection" && id === "disconnect" && parts.length === 2) {
      const body = await req.json();
      const response = json(await disconnectStore(body?.connectionId, req.headers.get("cookie") || ""));
      response.cookies.delete(previewCookie);
      return response;
    }
    if (manual && area === "connection" && parts.length === 1) {
      const body = await req.json();
      if (typeof body?.key !== "string") return json({error:"Paste the DataGhor connection key."}, 422);
      return json(await connectStore(body.key.trim(), fixtureId(String(body.customer))));
    }
    if (manual && !(await isConnected(true))) return json({ error:"Connect Padma Market on the Customers page first." }, 403);
    if (manual && area === "demo-customer" && parts.length === 1) {
      const created = await addDemoCustomer();
      return created ? json(created, 201) : json({error:"The synthetic customer directory is full."},409);
    }
    if (area === "customers" && id && parts.length === 3) {
      const customerId = fixtureId(id);
      const customer = await customerById(customerId);
      if (!customer) return json({ error: "Customer could not be found." }, 404);
      if (action === "staff-export") {
        const body = await req.json();
        if (!uuid.test(body?.request_id) || typeof body.bulk !== "boolean") {
          return json({ error: "Select an export and provide a request ID." }, 422);
        }
        return json(await staffExport(customerId, body.request_id, body.bulk));
      }
      if (action === "preview") {
        await linkCustomer(customerId);
        const response = json({ id: customerId });
        response.cookies.set(previewCookie, previewToken(customerId), {
          httpOnly: true, secure: !!process.env.HELPER_PUBLIC_ORIGIN, sameSite: "strict", path: "/", maxAge: previewSeconds,
        });
        return response;
      }
      if (action === "link") await linkCustomer(customerId);
      else if (action === "protect") await protect(customer);
      else if (action === "status") await syncState(customer);
      else if (action === "disclosure") {
        const body = await req.json();
        if (typeof body?.request_id !== "string" || !uuid.test(body.request_id)) {
          return json({ error: "A valid disclosure request ID is required." }, 422);
        }
        return json(await send(customerId, body.request_id));
      } else return json({ error: "This customer action does not exist." }, 404);
      return json(await profile(customerId));
    }
    if (area === "privacy" && id === "close" && parts.length === 2) {
      requirePreview(req, req.headers.get("x-helper-customer"));
      const response = json({ closed: true });
      response.cookies.delete(previewCookie);
      return response;
    }
    if (area === "privacy" && parts.length === 2) {
      const customerId = requirePreview(req, req.headers.get("x-helper-customer"));
      if (id === "consent") {
        const data = await req.json();
        if (!purposes.includes(data?.purpose) || typeof data?.granted !== "boolean") {
          return json({ error: "Select a valid privacy permission." }, 422);
        }
        return json(await consent(customerId, data.purpose, data.granted, data.language === "bn" || data.language === "en" ? data.language : undefined,
          typeof data.notice_version === "string" ? data.notice_version : undefined));
      }
      if (id === "promotional-sms" || id === "notice") {
        const data = await req.json();
        if (typeof data?.id !== "string" || !uuid.test(data.id)) {
          return json({error: "Provide a valid request reference."}, 422);
        }
        return json(id === "notice" ? await readCustomerNotice(customerId, data.id) : await promotionalMessage(customerId, data.id));
      }
      if (id === "export" || id === "erase") return json(await requestRight(customerId, id));
      if (id === "dispute") {
        const data = await req.json();
        if (typeof data?.correction_id !== "string" || !uuid.test(data.correction_id)) {
          return json({ error: "Choose a refused correction." }, 422);
        }
        return json(await requestRight(customerId, id, { correction_id: data.correction_id }));
      }
      if (id === "correction") {
        if (Number(req.headers.get("content-length")) > 2_150_000) {
          return json({ error: "Use a synthetic image under 2 MB." }, 413);
        }
        const form = await req.formData();
        const field = form.get("field");
        const value = form.get("value");
        const evidence = form.get("evidence");
        const documentType = form.get("document_kind") ?? "nid";
        if ((documentType !== "nid" && documentType !== "passport") || (field !== "name" && field !== "address") || typeof value !== "string" ||
            value.trim().length < 2 || value.length > 240 || !(evidence instanceof File) ||
            !evidence.size || evidence.size > 2_000_000 || !["image/png", "image/jpeg"].includes(evidence.type)) {
          return json({ error: "Provide a corrected value and a synthetic PNG or JPEG under 2 MB." }, 422);
        }
        const data = new FormData();
        data.set("field", field);
        data.set("value", value.trim());
        data.set("document_kind", documentType);
        data.set("evidence", evidence, field + "-evidence");
        return json(await requestRight(customerId, id, data));
      }
    }
    return json({ error: "This helper route does not exist." }, 404);
  } catch (error) { return fail(error); }
}
