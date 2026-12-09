"use strict";

const lookup = document.querySelector("#lookup");
const save = document.querySelector("#save");
const check = document.querySelector("#check");
const download = document.querySelector("#download");
const kind = document.querySelector("#kind");
const choice = document.querySelector("#choice");
const status = document.querySelector("#status");
let formats = [];

function announce(message, isError = false) {
  status.textContent = message;
  status.classList.toggle("error", isError);
  status.hidden = !message;
}

async function submit(endpoint, form) {
  const response = await fetch(endpoint, { method: "POST", body: new FormData(form) });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "The request failed. Please try again.");
  }
  return response;
}

function updateChoices() {
  const matching = formats.filter(option => option.kind === kind.value);
  choice.replaceChildren(...matching.map(option => new Option(option.label, option.token)));
  const preferred = matching.find(option => kind.value === "mp4" ? option.height === 720 : option.bitrate === 192);
  if (preferred) choice.value = preferred.token;
  document.querySelector("#format-hint").textContent = kind.value === "mp4"
    ? "MP4 includes audio. The list shows each available video source."
    : "Bitrate controls the MP3 encoding. The source audio limits the resulting quality.";
  download.textContent = "Download " + kind.value.toUpperCase();
}

kind.addEventListener("change", updateChoices);
lookup.addEventListener("submit", async event => {
  event.preventDefault();
  check.disabled = true;
  save.hidden = true;
  announce("Checking the available formats…");
  try {
    const data = await (await submit("/api/formats", lookup)).json();
    formats = data.options;
    document.querySelector("#video-title").textContent = data.title;
    kind.replaceChildren(...["mp4", "mp3"]
      .filter(value => formats.some(option => option.kind === value))
      .map(value => new Option(value === "mp4" ? "MP4 video" : "MP3 audio", value)));
    updateChoices();
    save.hidden = false;
    announce("Formats loaded. Choose a file type and quality below.");
  } catch (error) {
    announce(error.message, true);
  } finally {
    check.disabled = false;
  }
});

save.addEventListener("submit", async event => {
  event.preventDefault();
  download.disabled = true;
  check.disabled = true;
  kind.disabled = true;
  announce("Preparing your file. Larger videos may take several minutes.");
  try {
    const response = await submit("/api/download", save);
    const filename = /filename="?([^";]+)"?/i.exec(response.headers.get("Content-Disposition") || "");
    const objectUrl = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename?.[1] || "download." + kind.value;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
    announce("File sent to your browser’s downloads.");
  } catch (error) {
    announce(error.message, true);
  } finally {
    download.disabled = false;
    check.disabled = false;
    kind.disabled = false;
  }
});
