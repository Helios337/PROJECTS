(function () {
  document.documentElement.classList.add("js");

  const form = document.querySelector("[data-apply-form]");

  function beacon(kind) {
    if (!form) return;
    const body = new Blob([JSON.stringify({ kind: kind })], { type: "application/json" });
    if (navigator.sendBeacon) {
      navigator.sendBeacon("/api/event", body);
    } else {
      fetch("/api/event", { method: "POST", body: body, keepalive: true }).catch(function () {});
    }
  }

  if (form) {
    beacon("view");
    let started = false;
    form.addEventListener("focusin", function () {
      if (!started) {
        started = true;
        beacon("start");
      }
    });
    const serverAlert = document.querySelector(".form-card .alert-error");
    if (serverAlert) {
      serverAlert.scrollIntoView({ block: "center" });
    }
  }

  const reveals = document.querySelectorAll(".reveal");
  reveals.forEach(function (el) { el.classList.add("in"); });

  if (!form) return;

  const emailRe = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;
  const phoneRe = /^\+?[0-9\s().-]+$/;
  const submitButton = form.querySelector("[data-submit]");
  const submitLabel = form.querySelector("[data-submit-label]");

  function fieldError(input) {
    const field = input.closest(".field");
    if (!field) return null;
    return field.querySelector(".field-error");
  }

  function errorFor(input) {
    if (input.id === "name") {
      const value = input.value.trim();
      if (!value) return "Please tell us your name.";
      if (value.length < 2) return "That name looks a little short.";
      if (value.length > 80) return "Please keep your name under 80 characters.";
    }
    if (input.id === "email") {
      const value = input.value.trim();
      if (!value) return "Please add an email we can reach you on.";
      if (!emailRe.test(value) || value.length > 254) return "That email does not look right. Check for a typo.";
    }
    if (input.id === "phone") {
      const value = input.value.trim();
      if (!value) return "Please add a phone number we can reach you on.";
      if (value.length > 30 || !phoneRe.test(value)) return "Use digits, spaces, brackets, dots or dashes for your phone number.";
      const digits = value.replace(/\D/g, "");
      if (digits.length < 7 || digits.length > 15) return "That phone number looks incomplete. Include the country and area code.";
    }
    if (input.id === "link") {
      const raw = input.value.trim();
      if (!raw) return "Please add your LinkedIn or a portfolio link.";
      if (/\s/.test(raw)) return "Please add a single link without spaces.";
      const value = /^https?:\/\//i.test(raw) ? raw : "https://" + raw;
      try {
        const url = new URL(value);
        if ((url.protocol !== "http:" && url.protocol !== "https:") || !url.hostname) {
          return "Please use a full http or https link.";
        }
        if (url.hostname.indexOf(".") === -1 && url.hostname !== "localhost") {
          return "That link is missing a domain. Try linkedin.com/in/your-name.";
        }
      } catch (err) {
        return "That link does not look right. Try linkedin.com/in/your-name.";
      }
    }
    if (input.id === "current_role") {
      const value = input.value.trim();
      if (!value) return "Tell us what you do now. A short title is fine.";
      if (value.length < 2) return "That role title looks a little short.";
      if (value.length > 120) return "Please keep this under 120 characters.";
    }
    if (input.id === "why_fit") {
      const value = input.value.trim();
      if (!value) return "Tell us a little more, at least a sentence or two.";
      if (value.length < 30) return "A little more detail, please. At least 30 characters.";
      if (value.length > 2000) return "Please keep this under 2,000 characters.";
    }
    if (input.id === "resume" && input.files && input.files[0]) {
      const file = input.files[0];
      const name = file.name.toLowerCase();
      if (!/\.(pdf|doc|docx)$/.test(name)) return "Please upload a PDF, DOC or DOCX file.";
      if (file.size > 5 * 1024 * 1024) return "That file is over 5 MB. Please upload a smaller version.";
      if (file.size === 0) return "That file looks empty. Please try another one.";
    }
    return "";
  }

  function showError(input, message) {
    let el = fieldError(input);
    if (!el) {
      el = document.createElement("p");
      el.className = "field-error";
      el.id = input.id + "-error";
      const field = input.closest(".field");
      if (field) field.appendChild(el);
    }
    el.textContent = message;
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", el.id);
  }

  function clearError(input) {
    const field = input.closest(".field");
    if (!field) return;
    const el = field.querySelector(".field-error");
    if (el) el.remove();
    input.removeAttribute("aria-invalid");
    input.removeAttribute("aria-describedby");
  }

  function validate(input) {
    const message = errorFor(input);
    if (message) {
      showError(input, message);
      return false;
    }
    clearError(input);
    return true;
  }

  const fields = Array.prototype.slice.call(
    form.querySelectorAll("input:not([type=hidden]):not([type=file]), textarea, input[type=file]")
  ).filter(function (input) { return input.id && input.id !== "gotcha"; });

  fields.forEach(function (input) {
    input.addEventListener("blur", function () {
      if (input.id !== "resume" && !input.value.trim()) return;
      validate(input);
    });
    input.addEventListener("input", function () {
      if (input.getAttribute("aria-invalid") === "true") validate(input);
    });
  });

  form.addEventListener("submit", function (event) {
    let firstInvalid = null;
    fields.forEach(function (input) {
      if (!validate(input) && !firstInvalid) firstInvalid = input;
    });
    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus({ preventScroll: true });
      firstInvalid.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    if (submitButton) {
      submitButton.disabled = true;
      submitButton.classList.add("is-sending");
      if (submitLabel) submitLabel.textContent = "Sending...";
    }
  });

  const fileInput = form.querySelector("[data-file-input]");
  const fileDrop = form.querySelector("[data-file-drop]");
  const fileTitle = form.querySelector("[data-file-title]");
  if (fileInput && fileDrop && fileTitle) {
    function updateFile() {
      const file = fileInput.files && fileInput.files[0];
      fileTitle.textContent = file ? file.name : "Drop your resume here or browse";
      fileDrop.classList.toggle("has-file", Boolean(file));
      if (file) validate(fileInput);
    }
    fileInput.addEventListener("change", updateFile);
    ["dragenter", "dragover"].forEach(function (name) {
      fileDrop.addEventListener(name, function (event) {
        event.preventDefault();
        fileDrop.classList.add("dragging");
      });
    });
    ["dragleave", "drop"].forEach(function (name) {
      fileDrop.addEventListener(name, function (event) {
        event.preventDefault();
        fileDrop.classList.remove("dragging");
      });
    });
    fileDrop.addEventListener("drop", function (event) {
      if (event.dataTransfer && event.dataTransfer.files.length) {
        fileInput.files = event.dataTransfer.files;
        updateFile();
      }
    });
  }

  const counter = form.querySelector('[data-count-for="why_fit"]');
  const why = form.querySelector("#why_fit");
  if (counter && why) {
    function updateCount() {
      counter.textContent = why.value.length.toLocaleString("en-US") + " / 2,000";
    }
    why.addEventListener("input", updateCount);
    updateCount();
  }
})();
