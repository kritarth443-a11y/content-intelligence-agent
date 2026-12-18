import { useRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import {
  Button,
  ButtonLink,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Dialog,
  Dropdown,
  Input,
  Notification,
  buttonVariants,
} from "@/components/ui";
import type { ButtonSize, ButtonVariant, DropdownItem } from "@/components/ui";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Button and ButtonLink", () => {
  it("renders all variants and sizes and defaults to type='button'", () => {
    const variants: ButtonVariant[] = ["primary", "secondary", "ghost", "danger"];
    const sizes: ButtonSize[] = ["sm", "md", "lg"];

    for (const variant of variants) {
      for (const size of sizes) {
        const classes = buttonVariants({ variant, size });
        expect(classes.length).toBeGreaterThan(0);

        const { unmount } = render(
          <Button variant={variant} size={size}>
            {`${variant}-${size}`}
          </Button>,
        );
        const button = screen.getByRole("button", { name: `${variant}-${size}` });
        expect(button).toHaveAttribute("type", "button");
        expect(button).not.toBeDisabled();
        unmount();
      }
    }
  });

  it("supports disabled and loading states with aria-busy and suppresses clicks", () => {
    const onClick = vi.fn();
    const { rerender } = render(
      <Button disabled onClick={onClick}>
        Save
      </Button>,
    );

    const disabledBtn = screen.getByRole("button", { name: "Save" });
    expect(disabledBtn).toBeDisabled();
    fireEvent.click(disabledBtn);
    expect(onClick).not.toHaveBeenCalled();

    rerender(
      <Button
        loading
        onClick={onClick}
        leftIcon={<span data-testid="left-icon">L</span>}
        rightIcon={<span data-testid="right-icon">R</span>}
      >
        Saving
      </Button>,
    );

    const loadingBtn = screen.getByRole("button", { name: "Saving" });
    expect(loadingBtn).toBeDisabled();
    expect(loadingBtn).toHaveAttribute("aria-busy", "true");
    expect(screen.queryByTestId("left-icon")).not.toBeInTheDocument();
    expect(screen.queryByTestId("right-icon")).not.toBeInTheDocument();
    fireEvent.click(loadingBtn);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("renders ButtonLink as an anchor without nesting a button", () => {
    render(
      <ButtonLink href="/upload" variant="primary" size="md">
        Upload Video
      </ButtonLink>,
    );

    const link = screen.getByRole("link", { name: "Upload Video" });
    expect(link).toHaveAttribute("href", "/upload");
    expect(link.querySelector("button")).toBeNull();
  });
});

describe("Card", () => {
  it("renders Card with header, title, description, content, and footer", () => {
    render(
      <Card padding="lg" interactive data-testid="card-root">
        <CardHeader>
          <CardTitle as="h2">Clip Analysis</CardTitle>
          <CardDescription>Explainable 7-signal scoring overview.</CardDescription>
        </CardHeader>
        <CardContent>
          <p>Transcript context body</p>
        </CardContent>
        <CardFooter>
          <span>Footer metadata</span>
        </CardFooter>
      </Card>,
    );

    const card = screen.getByTestId("card-root");
    expect(card).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Clip Analysis" })).toBeInTheDocument();
    expect(screen.getByText("Explainable 7-signal scoring overview.")).toBeInTheDocument();
    expect(screen.getByText("Transcript context body")).toBeInTheDocument();
    expect(screen.getByText("Footer metadata")).toBeInTheDocument();
  });
});

describe("Input", () => {
  it("associates label, hint, and error message via aria-describedby and aria-invalid", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <Input
        id="project-name"
        label="Project Name"
        hint="Use a concise creator title."
        required
        onChange={onChange}
      />,
    );

    const input = screen.getByLabelText(/Project Name/i);
    expect(input).toHaveAttribute("id", "project-name");
    expect(input).toBeRequired();
    expect(input).not.toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAttribute("aria-describedby", "project-name-hint");
    expect(screen.getByText("Use a concise creator title.")).toHaveAttribute(
      "id",
      "project-name-hint",
    );

    fireEvent.change(input, { target: { value: "Studio Episode 1" } });
    expect(onChange).toHaveBeenCalledTimes(1);

    rerender(
      <Input
        id="project-name"
        label="Project Name"
        hint="Use a concise creator title."
        error="Project name is required."
        required
        onChange={onChange}
      />,
    );

    const erroredInput = screen.getByLabelText(/Project Name/i);
    expect(erroredInput).toHaveAttribute("aria-invalid", "true");
    expect(erroredInput).toHaveAttribute(
      "aria-describedby",
      "project-name-error project-name-hint",
    );
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Project name is required.");
    expect(alert).toHaveAttribute("id", "project-name-error");
  });
});

describe("Dialog", () => {
  function DialogHarness({ useInitialFocus = false }: { useInitialFocus?: boolean }) {
    const [open, setOpen] = useState(false);
    const inputRef = useRef<HTMLInputElement>(null);

    return (
      <div>
        <button type="button" onClick={() => setOpen(true)}>
          Open Dialog
        </button>
        <Dialog
          open={open}
          onClose={() => setOpen(false)}
          title="Rename Project"
          description="Choose a clear title for your recording."
          initialFocusRef={useInitialFocus ? inputRef : undefined}
        >
          <div>
            <label htmlFor="rename-input">Title</label>
            <input id="rename-input" ref={inputRef} type="text" defaultValue="Draft" />
            <button type="button" onClick={() => setOpen(false)}>
              Confirm
            </button>
          </div>
        </Dialog>
      </div>
    );
  }

  it("returns null when closed and renders accessible dialog attributes when open", () => {
    const onClose = vi.fn();
    const { rerender } = render(
      <Dialog open={false} onClose={onClose} title="Hidden Dialog">
        <p>Body</p>
      </Dialog>,
    );

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    rerender(
      <Dialog open onClose={onClose} title="Confirm Export" description="Exports an MP4 clip.">
        <button type="button">Export</button>
      </Dialog>,
    );

    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    const labelledBy = dialog.getAttribute("aria-labelledby");
    const describedBy = dialog.getAttribute("aria-describedby");
    expect(labelledBy).toBeTruthy();
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(labelledBy ?? "")).toHaveTextContent("Confirm Export");
    expect(document.getElementById(describedBy ?? "")).toHaveTextContent("Exports an MP4 clip.");
    expect(document.body.style.overflow).toBe("hidden");
  });

  it("closes on Escape and backdrop click, but not on dialog content click", () => {
    const onClose = vi.fn();
    render(
      <Dialog open onClose={onClose} title="Backdrop Test">
        <button type="button">Inside Action</button>
      </Dialog>,
    );

    const dialog = screen.getByRole("dialog");
    const backdrop = dialog.parentElement;
    expect(backdrop).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Inside Action" }));
    expect(onClose).not.toHaveBeenCalled();

    if (backdrop) {
      fireEvent.click(backdrop);
    }
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("moves focus into dialog on open, traps Tab/Shift+Tab, and restores focus to trigger on close", () => {
    render(<DialogHarness useInitialFocus />);

    const trigger = screen.getByRole("button", { name: "Open Dialog" });
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    fireEvent.click(trigger);

    const dialog = screen.getByRole("dialog");
    const closeBtn = within(dialog).getByRole("button", { name: "Close dialog" });
    const titleInput = within(dialog).getByLabelText("Title");
    const confirmBtn = within(dialog).getByRole("button", { name: "Confirm" });

    expect(document.activeElement).toBe(titleInput);

    // Tab forward from last focusable wraps to first focusable (Close button)
    confirmBtn.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(closeBtn);

    // Shift+Tab backward from first focusable wraps to last focusable (Confirm button)
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(confirmBtn);

    // Escape closes dialog and restores focus to the trigger button
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(document.activeElement).toBe(trigger);
    expect(document.body.style.overflow).toBe("");
  });
});

describe("Dropdown", () => {
  const sampleItems = (onSelect: (id: string) => void): DropdownItem[] => [
    { id: "rename", label: "Rename", onSelect: () => onSelect("rename") },
    {
      id: "disabled",
      label: "Locked Action",
      disabled: true,
      onSelect: () => onSelect("disabled"),
    },
    {
      id: "settings",
      label: "Workspace Settings",
      href: "/settings",
      onSelect: () => onSelect("settings"),
    },
    { id: "delete", label: "Delete", danger: true, onSelect: () => onSelect("delete") },
  ];

  it("sets menu ARIA attributes, renders header/footer outside role='menu', and supports keyboard navigation", () => {
    const onSelect = vi.fn();
    render(
      <Dropdown
        triggerLabel="Actions"
        items={sampleItems(onSelect)}
        header={<span>Local Dev Workspace</span>}
        footer={<span>Shortcut hints</span>}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Actions" });
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    // Open with ArrowDown -> focuses first enabled menuitem
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");

    const menu = screen.getByRole("menu");
    expect(trigger.getAttribute("aria-controls")).toBe(menu.getAttribute("id"));

    // Header and footer are outside role="menu"
    expect(within(menu).queryByText("Local Dev Workspace")).not.toBeInTheDocument();
    expect(within(menu).queryByText("Shortcut hints")).not.toBeInTheDocument();
    expect(screen.getByText("Local Dev Workspace")).toBeInTheDocument();
    expect(screen.getByText("Shortcut hints")).toBeInTheDocument();

    const renameItem = within(menu).getByRole("menuitem", { name: "Rename" });
    const settingsLink = within(menu).getByRole("menuitem", { name: "Workspace Settings" });
    const deleteItem = within(menu).getByRole("menuitem", { name: "Delete" });

    expect(settingsLink.tagName.toLowerCase()).toBe("a");
    expect(settingsLink).toHaveAttribute("href", "/settings");
    expect(document.activeElement).toBe(renameItem);

    // ArrowDown skips disabled item ("Locked Action") and moves to "Workspace Settings"
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement).toBe(settingsLink);

    // End jumps to last enabled item ("Delete")
    fireEvent.keyDown(menu, { key: "End" });
    expect(document.activeElement).toBe(deleteItem);

    // Home jumps back to first enabled item ("Rename")
    fireEvent.keyDown(menu, { key: "Home" });
    expect(document.activeElement).toBe(renameItem);

    // ArrowUp wraps to last enabled item ("Delete")
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    expect(document.activeElement).toBe(deleteItem);

    // Escape closes menu and restores focus to trigger
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(trigger);
  });

  it("invokes onSelect and closes on enabled item click while ignoring disabled items", () => {
    const onSelect = vi.fn();
    render(<Dropdown triggerLabel="Options" items={sampleItems(onSelect)} />);

    const trigger = screen.getByRole("button", { name: "Options" });
    fireEvent.click(trigger);

    const disabledItem = screen.getByRole("menuitem", { name: "Locked Action" });
    fireEvent.click(disabledItem);
    expect(onSelect).not.toHaveBeenCalled();
    expect(screen.getByRole("menu")).toBeInTheDocument();

    const renameItem = screen.getByRole("menuitem", { name: "Rename" });
    fireEvent.click(renameItem);
    expect(onSelect).toHaveBeenCalledWith("rename");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(document.activeElement).toBe(trigger);

    // Reopen and verify link item closes menu and fires onSelect
    fireEvent.click(trigger);
    const settingsLink = screen.getByRole("menuitem", { name: "Workspace Settings" });
    settingsLink.addEventListener("click", (event) => event.preventDefault(), { once: true });
    fireEvent.click(settingsLink);
    expect(onSelect).toHaveBeenCalledWith("settings");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});

describe("Notification", () => {
  it("uses polite status semantics for info/success and assertive alert semantics for warning/error", () => {
    const { rerender } = render(
      <Notification variant="info" title="Heads up" message="Checking pipeline queue." />,
    );
    const infoEl = screen.getByRole("status");
    expect(infoEl).toHaveAttribute("aria-live", "polite");
    expect(infoEl).toHaveTextContent("Heads up");
    expect(infoEl).toHaveTextContent("Checking pipeline queue.");

    rerender(<Notification variant="success" message="Clip approved." />);
    const successEl = screen.getByRole("status");
    expect(successEl).toHaveAttribute("aria-live", "polite");
    expect(successEl).toHaveTextContent("Clip approved.");

    rerender(<Notification variant="warning" message="Worker latency elevated." />);
    const warningEl = screen.getByRole("alert");
    expect(warningEl).toHaveAttribute("aria-live", "assertive");
    expect(warningEl).toHaveTextContent("Worker latency elevated.");

    rerender(<Notification variant="error" message="Upload validation failed." />);
    const errorEl = screen.getByRole("alert");
    expect(errorEl).toHaveAttribute("aria-live", "assertive");
    expect(errorEl).toHaveTextContent("Upload validation failed.");
  });

  it("renders optional dismiss button and calls onDismiss on click", () => {
    const onDismiss = vi.fn();
    const { rerender } = render(<Notification variant="info" message="No dismiss" />);
    expect(screen.queryByRole("button", { name: "Dismiss notification" })).not.toBeInTheDocument();

    rerender(<Notification variant="info" message="Dismissible" onDismiss={onDismiss} />);
    const dismissBtn = screen.getByRole("button", { name: "Dismiss notification" });
    fireEvent.click(dismissBtn);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
