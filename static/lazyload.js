// Scoped image observation: initialize once, even when there are no initial cards.
let lazyObserver;
function loadImage(img) {
  if (!img.hasAttribute("data-src")) return;
  img.src = img.dataset.src;
  img.removeAttribute("data-src");
}
function refreshLazyLoad(root = document) {
  if ("IntersectionObserver" in window && !lazyObserver) {
    lazyObserver = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          loadImage(entry.target);
          lazyObserver.unobserve(entry.target);
        }
      }
    }, {rootMargin: "50px"});
  }
  for (const img of root.querySelectorAll("img[data-src]")) {
    if (lazyObserver) lazyObserver.observe(img);
    else loadImage(img);
  }
}
window.refreshLazyLoad = refreshLazyLoad;
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => refreshLazyLoad());
} else refreshLazyLoad();
