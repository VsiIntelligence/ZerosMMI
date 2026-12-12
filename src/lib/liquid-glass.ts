/**
 * Applies the Liquid Glass material to all native and accessible button controls.
 * Delegated pointer events handle controls rendered later by React without
 * attaching listeners to each button or changing their click behaviour.
 */
const BUTTON_SELECTOR = [
  "button",
  'input[type="button"]',
  'input[type="submit"]',
  'input[type="reset"]',
  '[role="button"]',
  "a.zx-btn",
  "a.zx-icon-btn",
  "a.zx-chip",
  "a[class*=\"btn\"]',
].join(",");

function decorate(element: Element): void {
  if (!(element instanceof HTMLElement) || !element.matches(BUTTON_SELECTOR)) return;
  if (!element.classList.contains("lg")) element.classList.add("lg", "lg-btn");
  if (
    element.matches('[aria-label], [title]') &&
    element.querySelector("svg") &&
    !element.textContent?.trim()
  ) {
    element.classList.add("lg-icon");
  }
}

function scan(node: Node): void {
  if (node instanceof Element) decorate(node);
  if (node instanceof Element || node instanceof Document || node instanceof DocumentFragment) {
    node.querySelectorAll<HTMLElement>(BUTTON_SELECTOR).forEach(decorate);
  }
}

function targetButton(target: EventTarget | null): HTMLElement | null {
  if (!(target instanceof Element)) return null;
  const element = target.closest<HTMLElement>(BUTTON_SELECTOR);
  return element?.classList.contains("lg") ? element : null;
}

function setPointerLight(event: PointerEvent, element: HTMLElement): void {
  const rect = element.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const x = event.clientX - rect.left;
  const y = event.clientY - rect.top;
  element.style.setProperty("--mx", `${(x / rect.width) * 100}%`);
  element.style.setProperty("--my", `${(y / rect.height) * 100}%`);
  const angle = (Math.atan2(y - rect.height / 2, x - rect.width / 2) * 180) / Math.PI;
  element.style.setProperty("--lg-angle", `${angle}deg`);
}

export function installLiquidGlass(): () => void {
  if (typeof document === "undefined" || !document.documentElement) return () => undefined;

  scan(document.documentElement);

  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "attributes") {
        scan(record.target);
        continue;
      }
      record.addedNodes.forEach(scan);
    }
  });

  observer.observe(document.documentElement, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ["class", "role", "type"],
  });

  const onPointerMove = (event: PointerEvent) => {
    const element = targetButton(event.target);
    if (element) setPointerLight(event, element);
  };

  const onPointerDown = (event: PointerEvent) => {
    const element = targetButton(event.target);
    if (!element || element.matches(":disabled, [aria-disabled='true']")) return;
    setPointerLight(event, element);
    element.classList.add("lg-down");
  };

  const endPress = (animate: boolean) => {
    document.querySelectorAll<HTMLElement>(".lg-down").forEach((element) => {
      element.classList.remove("lg-down");
      if (!animate || element.matches(":disabled, [aria-disabled='true']")) return;
      element.classList.remove("lg-pop");
      void element.offsetWidth;
      element.classList.add("lg-pop");
    });
  };

  const onPointerUp = () => endPress(true);
  const onPointerCancel = () => endPress(false);
  const onAnimationEnd = (event: AnimationEvent) => {
    if (event.target instanceof HTMLElement) event.target.classList.remove("lg-pop");
  };

  document.addEventListener("pointermove", onPointerMove, { passive: true });
  document.addEventListener("pointerdown", onPointerDown, { passive: true });
  document.addEventListener("pointerup", onPointerUp, { passive: true });
  document.addEventListener("pointercancel", onPointerCancel, { passive: true });
  document.addEventListener("animationend", onAnimationEnd);

  return () => {
    observer.disconnect();
    document.removeEventListener("pointermove", onPointerMove);
    document.removeEventListener("pointerdown", onPointerDown);
    document.removeEventListener("pointerup", onPointerUp);
    document.removeEventListener("pointercancel", onPointerCancel);
    document.removeEventListener("animationend", onAnimationEnd);
    endPress(false);
  };
}
