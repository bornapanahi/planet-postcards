/* "Send this postcard" on planet pages.

   Adds two buttons next to the download link:
   - Share...: opens the phone's or browser's own share menu (the Web Share
     API). Only shown where the browser has one.
   - Copy link: puts the page's address on the clipboard.

   The shared link is the planet page; chat apps and social sites then show
   the planet's postcard picture as its preview (see website/postcard.py).
   No other sites' scripts, no cookies, nothing remembered. */

(function () {
  "use strict";

  var box = document.querySelector(".share");
  if (!box) return;
  var url = box.getAttribute("data-share-url");
  var title = box.getAttribute("data-share-title");
  var status = box.querySelector(".share-status");
  var nativeButton = box.querySelector('[data-share="native"]');
  var copyButton = box.querySelector('[data-share="copy"]');

  function say(text) {
    status.textContent = text;
    clearTimeout(say.timer);
    say.timer = setTimeout(function () { status.textContent = ""; }, 4000);
  }

  if (navigator.share) {
    nativeButton.hidden = false;
    nativeButton.addEventListener("click", function () {
      navigator.share({ title: title, url: url }).catch(function () {
        // Closing the share menu also lands here: nothing to report.
      });
    });
  }

  if (navigator.clipboard && window.isSecureContext) {
    copyButton.hidden = false;
    copyButton.addEventListener("click", function () {
      navigator.clipboard.writeText(url).then(
        function () { say("Link copied."); },
        function () { say("Couldn't copy. The address is " + url); }
      );
    });
  }
})();
