"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type {
  ButtonHTMLAttributes,
  KeyboardEvent as ReactKeyboardEvent,
  ReactNode,
  RefObject,
} from "react";

export interface DropdownItem {
  id: string;
  label: string;
  description?: string;
  disabled?: boolean;
  danger?: boolean;
  onSelect?: () => void;
  href?: string;
}

export interface DropdownRenderTriggerParams {
  open: boolean;
  triggerProps: ButtonHTMLAttributes<HTMLButtonElement> & {
    ref: RefObject<HTMLButtonElement | null>;
  };
}

export interface DropdownProps {
  triggerLabel?: string;
  renderTrigger?: (params: DropdownRenderTriggerParams) => ReactNode;
  items: DropdownItem[];
  header?: ReactNode;
  footer?: ReactNode;
  align?: "left" | "right";
  className?: string;
  menuClassName?: string;
}

function getEnabledMenuItems(menuElement: HTMLElement | null): HTMLElement[] {
  if (!menuElement) {
    return [];
  }
  return Array.from(menuElement.querySelectorAll<HTMLElement>('[role="menuitem"]')).filter(
    (item) => !item.hasAttribute("disabled") && item.getAttribute("aria-disabled") !== "true",
  );
}

export function Dropdown({
  triggerLabel = "Menu",
  renderTrigger,
  items,
  header,
  footer,
  align = "left",
  className,
  menuClassName,
}: DropdownProps) {
  const [open, setOpen] = useState(false);
  const triggerId = useId();
  const menuId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const pendingFocusRef = useRef<"first" | "last" | null>(null);

  const closeMenu = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    pendingFocusRef.current = null;
    if (restoreFocus) {
      triggerRef.current?.focus();
    }
  }, []);

  useEffect(() => {
    if (!open) {
      return;
    }

    const pendingFocus = pendingFocusRef.current;
    pendingFocusRef.current = null;
    const enabled = getEnabledMenuItems(menuRef.current);

    if (pendingFocus === "first") {
      const first = enabled[0];
      if (first) {
        first.focus();
      } else {
        menuRef.current?.focus();
      }
    } else if (pendingFocus === "last") {
      const last = enabled[enabled.length - 1];
      if (last) {
        last.focus();
      } else {
        menuRef.current?.focus();
      }
    } else {
      menuRef.current?.focus();
    }

    function handleOutsidePointer(event: PointerEvent | MouseEvent) {
      const target = event.target;
      if (target instanceof Node && containerRef.current?.contains(target)) {
        return;
      }
      const isInteractiveTarget =
        target instanceof Element &&
        Boolean(target.closest("a, button, input, select, textarea, [tabindex]"));
      closeMenu(!isInteractiveTarget);
    }

    document.addEventListener("pointerdown", handleOutsidePointer);
    document.addEventListener("mousedown", handleOutsidePointer);

    return () => {
      document.removeEventListener("pointerdown", handleOutsidePointer);
      document.removeEventListener("mousedown", handleOutsidePointer);
    };
  }, [open, closeMenu]);

  function handleTriggerClick() {
    setOpen((prev) => {
      const next = !prev;
      if (!next) {
        pendingFocusRef.current = null;
      }
      return next;
    });
  }

  function handleTriggerKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      pendingFocusRef.current = "first";
      setOpen(true);
      return;
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();
      pendingFocusRef.current = "last";
      setOpen(true);
      return;
    }

    if (!open && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      pendingFocusRef.current = "first";
      setOpen(true);
      return;
    }

    if (open && event.key === "Escape") {
      event.preventDefault();
      closeMenu(true);
    }
  }

  function handleMenuKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      closeMenu(true);
      return;
    }

    if (event.key === "Tab") {
      closeMenu(false);
      return;
    }

    const enabled = getEnabledMenuItems(menuRef.current);
    const first = enabled[0];
    const last = enabled[enabled.length - 1];

    if (!first || !last) {
      return;
    }

    const activeElement = document.activeElement;
    const currentIndex = activeElement instanceof HTMLElement ? enabled.indexOf(activeElement) : -1;

    if (event.key === "ArrowDown") {
      event.preventDefault();
      const nextIndex = currentIndex >= 0 ? (currentIndex + 1) % enabled.length : 0;
      enabled[nextIndex]?.focus();
      return;
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();
      const prevIndex =
        currentIndex >= 0
          ? (currentIndex - 1 + enabled.length) % enabled.length
          : enabled.length - 1;
      enabled[prevIndex]?.focus();
      return;
    }

    if (event.key === "Home") {
      event.preventDefault();
      first.focus();
      return;
    }

    if (event.key === "End") {
      event.preventDefault();
      last.focus();
      return;
    }

    if (event.key === " " && activeElement instanceof HTMLAnchorElement) {
      event.preventDefault();
      activeElement.click();
    }
  }

  const triggerProps: ButtonHTMLAttributes<HTMLButtonElement> & {
    ref: RefObject<HTMLButtonElement | null>;
  } = {
    ref: triggerRef,
    id: triggerId,
    type: "button",
    "aria-haspopup": "menu",
    "aria-expanded": open,
    "aria-controls": open ? menuId : undefined,
    onClick: handleTriggerClick,
    onKeyDown: handleTriggerKeyDown,
  };

  return (
    <div
      ref={containerRef}
      className={["relative inline-block text-left", className].filter(Boolean).join(" ")}
    >
      {renderTrigger ? (
        renderTrigger({ open, triggerProps })
      ) : (
        <button
          {...triggerProps}
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm font-medium text-zinc-100 transition-colors hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
        >
          <span>{triggerLabel}</span>
          <svg
            aria-hidden="true"
            className={["h-4 w-4 text-zinc-400 transition-transform", open ? "rotate-180" : ""]
              .filter(Boolean)
              .join(" ")}
            viewBox="0 0 20 20"
            fill="currentColor"
          >
            <path
              fillRule="evenodd"
              d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
              clipRule="evenodd"
            />
          </svg>
        </button>
      )}

      {open ? (
        <div
          className={[
            "absolute z-40 mt-2 w-64 rounded-xl border border-zinc-700 bg-zinc-900 text-zinc-100 shadow-xl",
            align === "right" ? "right-0" : "left-0",
            menuClassName,
          ]
            .filter(Boolean)
            .join(" ")}
        >
          {header ? (
            <div role="presentation" className="border-b border-zinc-800 px-3.5 py-2.5">
              {header}
            </div>
          ) : null}

          <div
            ref={menuRef}
            id={menuId}
            role="menu"
            aria-labelledby={triggerId}
            tabIndex={-1}
            onKeyDown={handleMenuKeyDown}
            className="p-1.5 focus:outline-none"
          >
            {items.map((item) => {
              const itemClasses = [
                "flex w-full flex-col rounded-lg px-3 py-2 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400",
                item.disabled
                  ? "cursor-not-allowed opacity-45"
                  : item.danger
                    ? "text-rose-400 hover:bg-rose-950/50 focus:bg-rose-950/50"
                    : "text-zinc-200 hover:bg-zinc-800 focus:bg-zinc-800",
              ]
                .filter(Boolean)
                .join(" ");

              if (item.href && !item.disabled) {
                return (
                  <Link
                    key={item.id}
                    href={item.href}
                    role="menuitem"
                    tabIndex={-1}
                    onClick={() => {
                      item.onSelect?.();
                      closeMenu(false);
                    }}
                    className={itemClasses}
                  >
                    <span className="font-medium">{item.label}</span>
                    {item.description ? (
                      <span className="mt-0.5 text-xs text-zinc-400">{item.description}</span>
                    ) : null}
                  </Link>
                );
              }

              return (
                <button
                  key={item.id}
                  type="button"
                  role="menuitem"
                  tabIndex={-1}
                  disabled={item.disabled}
                  aria-disabled={item.disabled || undefined}
                  onClick={() => {
                    if (item.disabled) {
                      return;
                    }
                    item.onSelect?.();
                    closeMenu(true);
                  }}
                  className={itemClasses}
                >
                  <span className="font-medium">{item.label}</span>
                  {item.description ? (
                    <span className="mt-0.5 text-xs text-zinc-400">{item.description}</span>
                  ) : null}
                </button>
              );
            })}
          </div>

          {footer ? (
            <div role="presentation" className="border-t border-zinc-800 px-3.5 py-2.5">
              {footer}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
