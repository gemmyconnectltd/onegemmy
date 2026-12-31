"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiErrorMessage, errorCategory, fieldErrorsOf, type ErrorCategory } from "@/lib/api/errors";
import { toast, wasPresented } from "@/lib/feedback";

/** The submission lifecycle every save follows (docs/ERROR_HANDLING.md): idle → submitting → success | failure.
 *
 *  - One submission at a time: a second press while one is running is ignored (no duplicate records).
 *  - Success is reported only after the server confirmed it (`success` toast, then `onSuccess`).
 *  - On failure the form's values are untouched; `error`, `message` and `fieldErrors` describe what went wrong, ready for
 *    `<FormErrorSummary error={error} />` and `<FieldErrors errors={fieldErrors}>`.
 *  - A save whose outcome is unknown (timeout) is reported as such and is never retried automatically.
 *
 *  `errorToast` also shows the failure as a toast: use it for actions without a form (a row button), not for forms,
 *  where the message belongs next to the fields. */
export function useSubmit<A extends unknown[], R>(
  action: (...args: A) => Promise<R>,
  options: { success?: string | ((result: R) => string); onSuccess?: (result: R) => void; onError?: (error: unknown) => void; errorToast?: boolean } = {},
) {
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setErrorState] = useState<unknown>(null);
  const optionsRef = useRef(options);
  useEffect(() => { optionsRef.current = options; });

  const submit = useCallback(async (...args: A): Promise<R | undefined> => {
    if (running.current) return undefined;
    running.current = true;
    setBusy(true);
    setErrorState(null);
    try {
      const result = await action(...args);
      const { success, onSuccess } = optionsRef.current;
      const text = typeof success === "function" ? success(result) : success;
      if (text) toast(text, "success");
      onSuccess?.(result);
      return result;
    } catch (caught) {
      setErrorState(caught);
      const { errorToast, onError } = optionsRef.current;
      if (errorToast && !wasPresented(caught)) toast(apiErrorMessage(caught), errorCategory(caught) === "TRANSACTION_STATE" ? "warning" : "error");
      onError?.(caught);
      return undefined;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, [action]);

  const reset = useCallback(() => setErrorState(null), []);
  return {
    submit,
    busy,
    error,
    /** One sentence for the whole failure ("" when none). */
    message: error ? apiErrorMessage(error) : "",
    /** The server's message per field ({} when none). */
    fieldErrors: error ? fieldErrorsOf(error) : {},
    category: (error ? errorCategory(error) : null) as ErrorCategory | null,
    /** Show a problem found before sending (client-side checks) in the same place as the server's. */
    setError: setErrorState,
    reset,
  };
}
