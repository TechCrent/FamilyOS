"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronsUpDown, Menu, X } from "lucide-react";
import { MembersProvider } from "./ui/PersonPicker";
import { PeopleFilterProvider, RecordsForPanel } from "./ui/PeopleFilter";
import { apiFetch } from "@/lib/api";
import { applyDocumentTheme } from "@/design/appearance";
import { clearSession, getFamilyGroupId, getToken, getUsername, rememberUsername, USERNAME_CHANGED, setFamilyGroupId } from "@/lib/session";
import { forgetPage, rememberPage } from "@/lib/returnTo";
import { CommandPalette } from "./CommandPalette";
import { Button } from "./ui/Button";
import { AskHost } from "./ui/ask";
import { StepUpDialog } from "./StepUpDialog";
import { ToastProvider } from "./ui/Toast";
import { AppearanceSwitch } from "./shell/AppearanceSwitch";
import { CrumbProvider, CrumbTrail } from "./ui/Crumbs";
import { FreshPage } from "./shell/FreshPage";
import { Mark } from "./brand/Mark";
import { AskPopup } from "./assistant/AskPopup";
import { TourProvider } from "./tour/TourProvider";
import { TourOffer } from "./tour/TourOffer";
import { hideAmountsNow, useAmountsGuard } from "@/lib/amountsShown";
import { CIRCLE_GROUPS, CIRCLE_HOME, CIRCLE_ITEMS, isCirclePath, isNavActive, NAV_GROUPS, NAV_ITEMS, SHELL_LINKS, type NavItem } from "./shell/navigation";

const OPEN_KEY = "fos.nav.open.v1";
const ASK = "/command-centre/ask";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  useAmountsGuard(pathname);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [username, setUsername] = useState<string | null>(null);
  const [isOperator, setIsOperator] = useState(false);
  const [isHolder, setIsHolder] = useState(false);
  const [idleSeconds, setIdleSeconds] = useState<number | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);
  const [unreadNotes, setUnreadNotes] = useState(0);
  const [familyReady, setFamilyReady] = useState(false);
  const [unfolded, setUnfolded] = useState<string[]>([]);
  const [moreBelow, setMoreBelow] = useState(false);
  const navRef = useRef<HTMLElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const openerRef = useRef<HTMLElement | null>(null);

  const visible = useMemo(
    () =>
      NAV_ITEMS.filter(
        (item) => (!item.operatorOnly || isOperator) && (!item.holderOnly || isHolder),
      ),
    [isOperator, isHolder],
  );

  useEffect(() => {
    const token = getToken();
    if (!token) {
      applyDocumentTheme("system");
      setFamilyReady(true);
      router.replace("/login");
      return;
    }
    setUsername(getUsername());
    const knownFamily = getFamilyGroupId();
    if (knownFamily) {
      setFamilyReady(true);
    } else {
      apiFetch<{ family_group_id: string }[]>("/families/mine/", { token })
        .then((families) => {
          const familyGroupId = families[0]?.family_group_id;
          if (familyGroupId) setFamilyGroupId(familyGroupId);
        })
        .catch(() => undefined)
        .finally(() => setFamilyReady(true));
    }
    apiFetch<{ username?: string; is_technical_operator?: boolean; is_console_holder?: boolean; surface?: string; surface_lock_enabled?: boolean; idle_timeout_seconds?: number | null }>("/auth/session/", {
      token,
      familyGroupId: getFamilyGroupId(),
    })
      .then((session) => {
        // ADR 0003: once the lock is on, only console sessions may use the console.
        if (session.surface_lock_enabled && session.surface !== "console") {
          clearSession();
          applyDocumentTheme("system");
          router.replace("/login?ended=1");
          return;
        }
        if (session.username) {
          rememberUsername(session.username);
          setUsername(session.username);
        }
        setIsOperator(Boolean(session.is_technical_operator));
        setIsHolder(Boolean(session.is_console_holder));
        setIdleSeconds(session.idle_timeout_seconds || null);
      })
      .catch(() => {
        setIsOperator(false);
        setIsHolder(false);
      });
  }, [router]);

  useEffect(() => {
    const follow = () => setUsername(getUsername());
    window.addEventListener(USERNAME_CHANGED, follow);
    return () => window.removeEventListener(USERNAME_CHANGED, follow);
  }, []);

  // The idle lock on a timer too, so a page left open is hidden on time and not at the next click
  //. The server still decides: /unlock asks it for the password.
  useEffect(() => {
    if (!idleSeconds) return;
    let last = Date.now();
    const seen = () => { last = Date.now(); };
    const events = ["pointerdown", "keydown", "scroll", "touchstart"] as const;
    events.forEach((e) => window.addEventListener(e, seen, { passive: true }));
    const timer = window.setInterval(() => {
      if (Date.now() - last >= idleSeconds * 1000 && !window.location.pathname.startsWith("/unlock")) {
        hideAmountsNow();
        rememberPage();
        window.location.href = "/unlock";
      }
    }, 15000);
    return () => {
      window.clearInterval(timer);
      events.forEach((e) => window.removeEventListener(e, seen));
    };
  }, [idleSeconds]);

  // Unread notifications: everything in Family mode, Family Circle's only in Circle mode. Just the
  // count (one row and the total). Rechecked on each page and when the inbox marks things read.
  useEffect(() => {
    const token = getToken();
    if (!token) return;
    const circleOnly = isCirclePath(pathname);
    const count = () => {
      apiFetch<{ count: number }>(`/notifications/?unread=true${circleOnly ? "&app=circle" : ""}&page=1&page_size=1`, { token, familyGroupId: getFamilyGroupId() })
        .then((page) => setUnreadNotes(page.count || 0))
        .catch(() => setUnreadNotes(0));
    };
    count();
    window.addEventListener("fos:notifications", count);
    return () => window.removeEventListener("fos:notifications", count);
  }, [pathname]);

  // Which nav groups this viewer keeps open besides the one they are in. A per-viewer convenience only.
  useEffect(() => {
    void Promise.resolve().then(() => {
      try {
        const saved = JSON.parse(window.localStorage.getItem(OPEN_KEY) || "[]");
        if (Array.isArray(saved)) setUnfolded(saved.filter((g): g is string => typeof g === "string"));
      } catch {
        // Storage unavailable: only the current group starts open.
      }
    });
  }, []);

  const toggleGroup = useCallback((group: string) => {
    setUnfolded((current) => {
      const next = current.includes(group) ? current.filter((g) => g !== group) : [...current, group];
      try {
        window.localStorage.setItem(OPEN_KEY, JSON.stringify(next));
      } catch {
        // Not remembered; still works for this visit.
      }
      return next;
    });
  }, []);

  // A fade at the bottom of the sidebar whenever more destinations sit below.
  useEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const update = () => setMoreBelow(nav.scrollHeight - nav.scrollTop - nav.clientHeight > 4);
    const frame = window.requestAnimationFrame(update);
    nav.addEventListener("scroll", update, { passive: true });
    const observer = new ResizeObserver(update);
    observer.observe(nav);
    return () => {
      window.cancelAnimationFrame(frame);
      nav.removeEventListener("scroll", update);
      observer.disconnect();
    };
  }, [unfolded, visible, pathname]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    setSheetOpen(false);
    setAccountOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!accountOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setAccountOpen(false);
    }
    function onDown(event: MouseEvent) {
      if (!(event.target as HTMLElement).closest?.(".account")) setAccountOpen(false);
    }
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [accountOpen]);

  // The navigation drawer is modal: focus moves in, stays in, and returns to the button that opened it.
  useEffect(() => {
    if (!sheetOpen) return;
    const opener = openerRef.current;
    const panel = panelRef.current;
    panel?.querySelector<HTMLElement>("button, a")?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setSheetOpen(false);
        return;
      }
      if (event.key !== "Tab" || !panel) return;
      const items = Array.from(panel.querySelectorAll<HTMLElement>("a[href], button:not([disabled])"));
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      opener?.focus?.();
    };
  }, [sheetOpen]);

  function openSheet(event: React.MouseEvent<HTMLElement>) {
    openerRef.current = event.currentTarget;
    setSheetOpen(true);
  }

  async function logout() {
    hideAmountsNow();
    const token = getToken();
    try {
      if (token) await apiFetch("/auth/logout/", { method: "POST", token });
    } catch {
      // Local clear still required.
    }
    forgetPage();
    clearSession();
    applyDocumentTheme("system");
    router.replace("/login");
  }

  // Family or Circle management: the whole console switches, so the two never mix.
  const circleMode = isCirclePath(pathname);

  function renderLinks(items: NavItem[], where: string) {
    return (circleMode ? CIRCLE_GROUPS : NAV_GROUPS).map((group) => {
      const links = items.filter((item) => item.group === group && item.href !== ASK); // Ask FamilyAI has its own place at the top
      if (links.length === 0) return null;
      const holdsCurrent = links.some((link) => isNavActive(pathname, link.href));
      const open = holdsCurrent || unfolded.includes(group);
      const listId = `nav-${where}-${group.toLowerCase().replace(/\s+/g, "-")}`;
      return (
        <div className="nav-group" key={group}>
          <button
            type="button"
            className="nav-label"
            aria-expanded={open}
            aria-controls={listId}
            onClick={() => toggleGroup(group)}
            disabled={holdsCurrent}
            title={holdsCurrent ? "Open: it holds the page you're on" : undefined}
          >
            {group}
            <ChevronDown size={14} aria-hidden="true" className="nav-label-chevron" />
          </button>
          <div className={open ? "nav-group-links" : "nav-group-links closed"} id={listId}>
          <div>
          {links.map((link) => {
            const Icon = link.icon;
            return (
              <Link key={link.href} href={link.href} className={isNavActive(pathname, link.href) ? "active" : undefined} data-tour={where === "side" ? `nav:${link.href}` : undefined}>
                <Icon size={16} aria-hidden="true" />
                {link.label}
              </Link>
            );
          })}
          </div>
          </div>
        </div>
      );
    });
  }

  const SEARCH = SHELL_LINKS.find((link) => link.href.endsWith("/search")) || SHELL_LINKS[0];
  const NOTES_LINK = SHELL_LINKS.find((link) => link.href.endsWith("/notifications")) || SHELL_LINKS[1];
  const NOTES = circleMode ? { ...NOTES_LINK, href: `${CIRCLE_HOME}/notifications` } : NOTES_LINK;

  const askItem = visible.find((item) => item.href === ASK);
  const askLink = askItem && !circleMode ? (
    <Link href={ASK} className={isNavActive(pathname, ASK) ? "nav-ask active" : "nav-ask"}>
      <askItem.icon size={16} aria-hidden="true" />
      {askItem.label}
    </Link>
  ) : null;

  return (
    <ToastProvider>
      <CrumbProvider>
      <MembersProvider>
      <PeopleFilterProvider>
      <TourProvider>
      <div className="shell">
        <a className="skip-link" href="#content">Skip to content</a>
        <aside className="sidebar">
          <Link href={circleMode ? CIRCLE_HOME : "/command-centre"} className="brand" aria-label={circleMode ? "Family Circle home" : "FamilyOS home"}>
            <Mark size={28} circle={circleMode} />
            <span>{circleMode ? "Family Circle" : "FamilyOS"}</span>
          </Link>
          <div className="mode-switch" role="group" aria-label="What you're managing">
            <Link href="/command-centre" className={circleMode ? "mode-option" : "mode-option active"} aria-current={circleMode ? undefined : "true"}>
              Family
            </Link>
            <Link href={CIRCLE_HOME} className={circleMode ? "mode-option active" : "mode-option"} aria-current={circleMode ? "true" : undefined}>
              Circle
            </Link>
          </div>
          <nav className="nav nav-top" aria-label="Shortcuts">
            {askLink}
            <Link href={SEARCH.href} className={isNavActive(pathname, SEARCH.href) ? "active" : undefined}>
              <SEARCH.icon size={16} aria-hidden="true" />
              {SEARCH.label}
              <kbd className="nav-kbd" aria-label="Shortcut Control K">Ctrl K</kbd>
            </Link>
            <Link href={NOTES.href} className={isNavActive(pathname, NOTES.href) ? "active" : undefined}>
              <NOTES.icon size={16} aria-hidden="true" />
              {NOTES.label}
              {unreadNotes > 0 ? (
                <span className="nav-count">
                  {unreadNotes}
                  <span className="sr-only"> unread</span>
                </span>
              ) : null}
            </Link>
          </nav>
          <nav className={moreBelow ? "nav sidebar-nav more-below" : "nav sidebar-nav"} aria-label="Primary" ref={navRef}>
            {renderLinks(circleMode ? CIRCLE_ITEMS : visible, "side")}
          </nav>
          {familyReady && !circleMode ? <RecordsForPanel /> : null}
          <div className="sidebar-foot">
            <div className="account">
              <button
                type="button"
                className="account-button"
                onClick={() => setAccountOpen((open) => !open)}
                aria-expanded={accountOpen}
                aria-controls="account-menu"
              >
                <span className="account-avatar" aria-hidden="true">{(username || "?").slice(0, 2).toUpperCase()}</span>
                <span className="account-text">
                  <span className="account-name">{username || "Signed in"}</span>
                  {isHolder ? <span className="account-kind">Console holder</span> : null}
                </span>
                <ChevronsUpDown size={14} aria-hidden="true" className="account-chevron" />
              </button>
              {accountOpen ? (
                <div className="account-menu" id="account-menu">
                  <AppearanceSwitch compact />
                  <Link href="/command-centre/security">Security and devices</Link>
                  <button type="button" onClick={() => setPaletteOpen(true)}>Commands (Ctrl K)</button>
                  <button type="button" className="danger" onClick={() => void logout()}>Sign out</button>
                </div>
              ) : null}
            </div>
          </div>
        </aside>
        <div className="shell-body">
          <header className="phone-bar">
            <button type="button" className="ui-icon-btn phone-menu" aria-label="Open navigation" aria-expanded={sheetOpen} onClick={openSheet}>
              <Menu size={20} aria-hidden="true" />
            </button>
            <Link href={circleMode ? CIRCLE_HOME : "/command-centre"} className="brand" aria-label={circleMode ? "Family Circle home" : "FamilyOS home"}>
              <Mark size={22} circle={circleMode} />
              <span>{circleMode ? "Family Circle" : "FamilyOS"}</span>
            </Link>
            <div className="phone-bar-actions">
              <Link href={SEARCH.href} className="ui-icon-btn" aria-label="Search">
                <SEARCH.icon size={18} aria-hidden="true" />
              </Link>
              <Link href={NOTES.href} className="ui-icon-btn phone-notes" aria-label={unreadNotes > 0 ? `Notifications, ${unreadNotes} unread` : "Notifications"}>
                <NOTES.icon size={18} aria-hidden="true" />
                {unreadNotes > 0 ? <span className="phone-dot" aria-hidden="true" /> : null}
              </Link>
            </div>
          </header>
          <FreshPage page={pathname} skip={pathname.startsWith(ASK)} top={<CrumbTrail />}>{familyReady ? children : null}</FreshPage>
        </div>
        {sheetOpen ? (
          <div
            className="shell-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="Navigation"
            onMouseDown={(event) => {
              if (event.target !== event.currentTarget) return;
              // Without this the browser moves focus to the page after the drawer has returned it to its button.
              event.preventDefault();
              setSheetOpen(false);
            }}
          >
            <div className="shell-sheet-panel" ref={panelRef}>
              <div className="shell-sheet-head">
                <span className="brand">
                  <Mark size={22} circle={circleMode} />
                  <span>{circleMode ? "Family Circle" : "FamilyOS"}</span>
                </span>
                <button type="button" className="ui-icon-btn" aria-label="Close navigation" onClick={() => setSheetOpen(false)}>
                  <X size={18} aria-hidden="true" />
                </button>
              </div>
              <nav className="nav" aria-label="All destinations" onClick={(event) => { if ((event.target as HTMLElement).closest("a")) setSheetOpen(false); }}>
                <div className="nav-group nav-top">
                  {askLink}
                  {SHELL_LINKS.map((link) => {
                    const Icon = link.icon;
                    return (
                      <Link key={link.href} href={link.href} className={isNavActive(pathname, link.href) ? "active" : undefined}>
                        <Icon size={16} aria-hidden="true" />
                        {link.label}
                      </Link>
                    );
                  })}
                </div>
                {renderLinks(circleMode ? CIRCLE_ITEMS : visible, "sheet")}
              </nav>
              {familyReady ? <RecordsForPanel /> : null}
              <div className="shell-sheet-foot">
                <AppearanceSwitch />
                <Button variant="secondary" type="button" onClick={() => void logout()}>Sign out</Button>
              </div>
            </div>
          </div>
        ) : null}
        {familyReady && username ? <AskPopup /> : null}
        <AskHost />
        <StepUpDialog />
        {familyReady && username ? <TourOffer username={username} allowed={visible.map((item) => item.href)} /> : null}
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          destinations={[...SHELL_LINKS, ...visible]}
        />
      </div>
      </TourProvider>
      </PeopleFilterProvider>
      </MembersProvider>
      </CrumbProvider>
    </ToastProvider>
  );
}
