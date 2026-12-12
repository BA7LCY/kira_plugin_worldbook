/* Keep fixed overlays inside the part of an embedded iframe that the host
   page actually shows. Mobile browsers can lay the host page out at 100vh
   (the large viewport) while the address bar covers its bottom, so an iframe
   sized from that layout is taller than the visible screen. Fixed elements
   inside the iframe then put their footer below the fold. */
(function () {
  "use strict";

  var CLIPPED_CLASS = "wb-viewport-clipped";
  var MIN_USABLE_HEIGHT = 200;
  var frame = null;
  var parentWindow = null;
  var scheduled = false;

  function round(value) {
    return Math.round(value * 100) / 100;
  }

  function measure() {
    if (!frame || !parentWindow) return null;

    var viewport = parentWindow.visualViewport;
    var parentHeight = parentWindow.innerHeight || 0;
    var visibleViewportHeight = parentHeight;
    var viewportTop = 0;
    if (viewport) {
      visibleViewportHeight = Math.min(parentHeight || viewport.height, viewport.height);
      viewportTop = viewport.offsetTop || 0;
    }

    // clientTop/clientHeight measure the iframe's content box, so a border
    // between the host layout and this document is not counted as usable.
    var rect = frame.getBoundingClientRect();
    var contentTop = rect.top + (frame.clientTop || 0);
    var contentHeight = frame.clientHeight || rect.height;
    var top = Math.max(0, viewportTop - contentTop);
    var bottom = Math.min(contentHeight, viewportTop + visibleViewportHeight - contentTop);

    return {
      top: round(top),
      height: round(Math.max(0, bottom - top)),
      innerHeight: window.innerHeight
    };
  }

  function clear() {
    var root = document.documentElement;
    root.classList.remove(CLIPPED_CLASS);
    root.style.removeProperty("--wb-visible-top");
    root.style.removeProperty("--wb-visible-height");
  }

  function apply() {
    scheduled = false;
    var root = document.documentElement;
    var view = measure();
    if (!view || view.height < MIN_USABLE_HEIGHT || view.height + 1 >= view.innerHeight) {
      clear();
      return;
    }
    root.style.setProperty("--wb-visible-top", view.top + "px");
    root.style.setProperty("--wb-visible-height", view.height + "px");
    root.classList.add(CLIPPED_CLASS);
  }

  function schedule() {
    if (scheduled) return;
    scheduled = true;
    window.requestAnimationFrame(apply);
  }

  function connect() {
    if (window.parent === window) return;

    try {
      frame = window.frameElement;
      if (!frame) return;
      parentWindow = window.parent;
      // Accessing visualViewport also proves the parent document is readable.
      void parentWindow.visualViewport;
    } catch (err) {
      frame = null;
      parentWindow = null;
      return;
    }

    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, { passive: true });
    parentWindow.addEventListener("resize", schedule);
    parentWindow.addEventListener("scroll", schedule, { passive: true, capture: true });
    parentWindow.addEventListener("orientationchange", schedule);

    var viewport = parentWindow.visualViewport;
    if (viewport) {
      viewport.addEventListener("resize", schedule);
      viewport.addEventListener("scroll", schedule);
    }

    schedule();
    // The host may still be settling the iframe layout when this script runs.
    window.setTimeout(schedule, 0);
    window.setTimeout(schedule, 250);
  }

  window.WB_VIEWPORT = { refresh: apply, schedule: schedule, measure: measure };
  connect();
}());
