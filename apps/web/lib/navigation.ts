export type NavIconKey =
  | "dashboard"
  | "upload"
  | "projects"
  | "analysis"
  | "clips"
  | "publishing"
  | "exports"
  | "style-coach"
  | "settings";

export interface NavItem {
  id: NavIconKey;
  label: string;
  href: string;
  description: string;
  matchPrefix?: boolean;
}

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export interface RouteHeaderMeta {
  title: string;
  breadcrumbs: BreadcrumbItem[];
}

export const PRIMARY_NAV_ITEMS: readonly NavItem[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    href: "/dashboard",
    description: "Workspace overview and live backend readiness",
  },
  {
    id: "upload",
    label: "Upload",
    href: "/upload",
    description: "Ingest and validate long-form creator video",
  },
  {
    id: "projects",
    label: "Projects",
    href: "/projects",
    description: "Manage video projects and processing workspaces",
    matchPrefix: true,
  },
  {
    id: "analysis",
    label: "Analysis",
    href: "/analysis",
    description: "Timestamped transcript and topic intelligence",
  },
  {
    id: "clips",
    label: "Clips",
    href: "/clips",
    description: "7-signal explainable short-form clip candidates",
  },
  {
    id: "publishing",
    label: "Publishing",
    href: "/publishing",
    description: "Hooks, titles, captions, hashtags, CTAs, and copy exports",
    matchPrefix: true,
  },
  {
    id: "exports",
    label: "Exports",
    href: "/exports",
    description: "Clip editing, templates, burned subtitles, branding, and video downloads",
    matchPrefix: true,
  },
  {
    id: "style-coach",
    label: "Style Coach",
    href: "/style-coach",
    description: "Reference pacing blueprints and timestamped editing coach",
    matchPrefix: true,
  },
  {
    id: "settings",
    label: "Settings",
    href: "/settings",
    description: "Local workspace defaults and readiness checks",
  },
] as const;

export const PUBLIC_AUTH_ROUTES: readonly string[] = [
  "/login",
  "/register",
  "/forgot-password",
  "/reset-password",
  "/verify-email",
  "/accept-invite",
] as const;

export function normalizePathname(pathname: string | null | undefined): string {
  if (!pathname) {
    return "/dashboard";
  }
  if (pathname.length > 1 && pathname.endsWith("/")) {
    return pathname.slice(0, -1);
  }
  return pathname;
}

export function isPublicAuthRoute(pathname: string | null | undefined): boolean {
  const current = normalizePathname(pathname);
  return PUBLIC_AUTH_ROUTES.includes(current);
}

export function isNavItemActive(item: NavItem, pathname: string | null | undefined): boolean {
  const current = normalizePathname(pathname);
  if (current === item.href) {
    return true;
  }
  if (item.matchPrefix && current.startsWith(`${item.href}/`)) {
    return true;
  }
  return false;
}

export function getRouteHeaderMeta(pathname: string | null | undefined): RouteHeaderMeta {
  const current = normalizePathname(pathname);

  if (current === "/" || current === "/dashboard") {
    return {
      title: "Dashboard",
      breadcrumbs: [{ label: "Workspace" }, { label: "Dashboard" }],
    };
  }

  if (current.startsWith("/projects/")) {
    return {
      title: "Project Workspace",
      breadcrumbs: [
        { label: "Workspace" },
        { label: "Projects", href: "/projects" },
        { label: "Project Workspace" },
      ],
    };
  }

  if (current.startsWith("/clips/") && current.endsWith("/publishing")) {
    return {
      title: "Publishing Studio",
      breadcrumbs: [
        { label: "Workspace" },
        { label: "Clips", href: "/clips" },
        { label: "Publishing Studio" },
      ],
    };
  }

  if (current === "/login") {
    return { title: "Sign In", breadcrumbs: [{ label: "Account" }, { label: "Sign In" }] };
  }
  if (current === "/register") {
    return {
      title: "Create Account",
      breadcrumbs: [{ label: "Account" }, { label: "Create Account" }],
    };
  }
  if (current === "/forgot-password") {
    return {
      title: "Forgot Password",
      breadcrumbs: [{ label: "Account" }, { label: "Forgot Password" }],
    };
  }
  if (current === "/reset-password") {
    return {
      title: "Reset Password",
      breadcrumbs: [{ label: "Account" }, { label: "Reset Password" }],
    };
  }
  if (current === "/verify-email") {
    return {
      title: "Verify Email",
      breadcrumbs: [{ label: "Account" }, { label: "Verify Email" }],
    };
  }
  if (current === "/accept-invite") {
    return {
      title: "Accept Invitation",
      breadcrumbs: [{ label: "Account" }, { label: "Accept Invitation" }],
    };
  }

  const matched = PRIMARY_NAV_ITEMS.find((item) => isNavItemActive(item, current));
  if (matched) {
    return {
      title: matched.label,
      breadcrumbs: [{ label: "Workspace" }, { label: matched.label }],
    };
  }

  return {
    title: "Workspace",
    breadcrumbs: [{ label: "Workspace" }],
  };
}
