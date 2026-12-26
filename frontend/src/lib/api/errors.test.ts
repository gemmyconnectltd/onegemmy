import { describe, expect, it } from "vitest";
import {
  apiErrorMessage, errorCategory, errorFromBody, fieldErrorsOf, humanField, isRetryableError, toRequestError, UNCERTAIN_WRITE_MESSAGE,
} from "./errors";
import { dismissToast, feedbackStore, toast } from "../feedback";

describe("errorFromBody", () => {
  it("reads the standard envelope", () => {
    const e = errorFromBody(422, {
      success: false, message: "Please correct 2 fields. Name is required. Selling price must be greater than zero.",
      detail: "Please correct 2 fields. Name is required. Selling price must be greater than zero.",
      code: "VALIDATION_ERROR", field_errors: { name: ["Name is required."], selling_price: ["Selling price must be greater than zero."] },
      request_id: "abc123def456",
    });
    expect(e.code).toBe("VALIDATION_ERROR");
    expect(e.requestId).toBe("abc123def456");
    expect(fieldErrorsOf(e)).toEqual({ name: "Name is required.", selling_price: "Selling price must be greater than zero." });
    expect(errorCategory(e)).toBe("FORM_VALIDATION");
  });

  it("understands FastAPI's legacy 422 list and names the fields", () => {
    const e = errorFromBody(422, { detail: [{ loc: ["body", "quantity"], msg: "Input should be greater than 0" }, { loc: ["body", "supplier_id"], msg: "Field required" }] });
    expect(fieldErrorsOf(e)).toEqual({ quantity: "Input should be greater than 0", supplier_id: "Field required" });
    expect(e.detail).toBe("Quantity: Input should be greater than 0. Supplier: Field required");
  });

  it("replaces words that tell a person nothing", () => {
    expect(errorFromBody(500, { message: "Internal server error" }).detail).toMatch(/problem on our side/);
    expect(errorFromBody(403, { detail: "Not permitted to perform this action" }).detail).toMatch(/permission/);
    expect(errorFromBody(404, null, "Not Found").detail).toMatch(/couldn't find/);
    expect(errorFromBody(502, null, "").detail).toMatch(/problem on our side/);
  });

  it("keeps the server's own business message and extra data", () => {
    const e = errorFromBody(409, { message: "The prices changed", code: "PRICE_CHANGED", errors: [{ line: 1 }] });
    expect(e.detail).toBe("The prices changed");
    expect(e.errors).toEqual([{ line: 1 }]);
    expect(errorCategory(e)).toBe("TRANSACTION_STATE");
  });

  it("adds the support reference to server failures", () => {
    const e = errorFromBody(500, { message: "We couldn't complete your request.", request_id: "deadbeefcafe" });
    expect(apiErrorMessage(e)).toContain("Reference: deadbeef.");
  });
});

describe("categories", () => {
  it.each([
    [{ status: 403, detail: "x", kind: "http" }, "PERMISSION"],
    [{ status: 404, detail: "x", kind: "http" }, "NOT_FOUND"],
    [{ status: 409, detail: "x", kind: "http", code: "DUPLICATE" }, "CONFLICT"],
    [{ status: 400, detail: "x", kind: "http" }, "BUSINESS_RULE"],
    [{ status: 422, detail: "x", kind: "http", fieldErrors: { a: ["x"] } }, "FIELD_VALIDATION"],
    [{ status: 0, detail: "x", kind: "network" }, "NETWORK"],
    [{ status: 500, detail: "x", kind: "http" }, "SERVER"],
  ] as const)("%o -> %s", (error, category) => expect(errorCategory(error)).toBe(category));
});

describe("uncertain writes", () => {
  it("a timed-out save may have been saved: say so and never retry it", () => {
    const e = toRequestError(new Error("aborted"), true, "POST");
    expect(e.uncertain).toBe(true);
    expect(e.detail).toBe(UNCERTAIN_WRITE_MESSAGE);
    expect(errorCategory(e)).toBe("TRANSACTION_STATE");
    expect(isRetryableError(e)).toBe(false);
  });
  it("a timed-out read is just a timeout and may be retried", () => {
    const e = toRequestError(new Error("aborted"), true, "GET");
    expect(e.uncertain).toBeUndefined();
    expect(isRetryableError(e)).toBe(true);
  });
});

describe("apiErrorMessage", () => {
  it("keeps a screen's own { detail } message", () => {
    expect(apiErrorMessage({ detail: "Enter a valid order date." }, "fallback")).toBe("Enter a valid order date.");
  });
});

describe("humanField", () => {
  it("spells request fields for people", () => {
    expect(humanField("supplier_id")).toBe("Supplier");
    expect(humanField("selling_price")).toBe("Selling price");
    expect(humanField("lines.0.quantity")).toBe("Line 1 quantity");
  });
});

describe("toasts", () => {
  it("never shows the same message twice and errors can be dismissed", () => {
    toast("Saved", "success");
    toast("Saved", "success");
    expect(feedbackStore.get().toasts.filter((t) => t.message === "Saved")).toHaveLength(1);
    const id = toast("Could not save", "error");
    dismissToast(id);
    expect(feedbackStore.get().toasts.find((t) => t.id === id)).toBeUndefined();
  });
});
