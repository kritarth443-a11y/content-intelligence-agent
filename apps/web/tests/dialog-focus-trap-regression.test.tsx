import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Dialog } from "@/components/ui";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  document.body.style.overflow = "";
});

describe("Dialog focus-trap regression", () => {
  it("wraps Shift+Tab to the last focusable element when the dialog container itself has focus", () => {
    render(
      <div>
        <button type="button">Outside Trigger</button>
        <Dialog open onClose={vi.fn()} title="Focus Trap Regression">
          <p>Non-interactive dialog body</p>
          <button type="button">Confirm Action</button>
        </Dialog>
      </div>,
    );

    const dialog = screen.getByRole("dialog");
    const confirmBtn = screen.getByRole("button", { name: "Confirm Action" });

    // Clicking non-interactive content inside a tabIndex={-1} dialog focuses the dialog container
    dialog.focus();
    expect(document.activeElement).toBe(dialog);

    const shiftTabEvent = new KeyboardEvent("keydown", {
      key: "Tab",
      shiftKey: true,
      bubbles: true,
      cancelable: true,
    });
    document.dispatchEvent(shiftTabEvent);

    expect(shiftTabEvent.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(confirmBtn);
  });
});
