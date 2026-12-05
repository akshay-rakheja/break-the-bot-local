"use strict";
// The service worker's offline screen: retry on tap, and by itself once the network is back.
(function () {
  const retry = () => location.reload();
  document.getElementById("retryBtn").addEventListener("click", retry);
  addEventListener("online", retry);
})();
