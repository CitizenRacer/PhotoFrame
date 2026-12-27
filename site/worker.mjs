// Only serve static content. No OAuth callback, access tokens or photo requests
// pass through this Worker. Artwork is embedded for an independent deployment.
import { hero, icon } from "./art.mjs";

const repo = "https://github.com/CitizenRacer/PhotoFrame";
const privacy = "https://photoframe.koz2.net/privacy";
const terms = "https://photoframe.koz2.net/terms";
const questions = `<h2>Questions</h2><p>For private questions, use the support email on the Google consent screen. For technical issues, visit <a href="${repo}/issues">project support</a>. Issues are public. Keep photos, pairing codes and credentials private.</p>`;
const pages = new Map([
  ["/", ["PhotoFrame", `<div class="intro"><div><small>Color ePaper &nbsp; / &nbsp; 7.09 inches</small>
    <h1>PhotoFrame</h1><p class="lead">Bring a favorite Google Photos album to your desk.</p>
    <p>PhotoFrame displays portraits on a six-color ePaper screen. Every half hour during the workday, the frame wakes up, chooses a portrait and prepares it for the display.</p>
    <a class="cta" href="${repo}#standalone-esphome-firmware-experimental">Set up your frame ↗</a></div>
    <img src="/frame.webp" width="480" height="480" alt="Illustrated picture frame around a mountain lake at sunset"></div>
    <section><h2>Choose what appears</h2><p>Pair the frame over USB. Sign in with Google on your own device and select the album called <strong>Photo Frame</strong>. Google Photos provides the selected media through its Ambient API. PhotoFrame requests read access to display the pictures. It does not edit your library.</p>
    <h2>From your album to the screen</h2><p>The frame connects directly to Google over Wi-Fi and converts each image locally. This website never receives your photos. The screen keeps its last image even without power.</p>
    <p>Read the <a href="${privacy}">privacy policy</a> or <a href="${terms}">terms of service</a> before pairing.</p></section>`]],
  ["/privacy", ["Privacy policy", `<h1>Privacy policy</h1><small>Effective December 27, 2026</small>
    <p class="lead">PhotoFrame is a personal ePaper photo viewer. This policy covers its standalone firmware, desktop installer and this website.</p>
    <h2>Google Photos access</h2><p>When you authorize PhotoFrame, the installer and frame use the Google Photos Ambient API to access media sources you select. They read album names, identifiers, image dimensions, file types and media URLs to locate portraits. They download images to test compatibility and display them. PhotoFrame does not modify your Google Photos library.</p>
    <h2>Storage and retention</h2><p>The desktop check processes images in memory. USB installation uses temporary settings files. Your downloaded OAuth client file and firmware signing key remain on your computer until you delete them. The frame stores Wi-Fi settings, device identifiers and Google credentials in unencrypted flash until replaced or erased. Keep the device physically secure.</p>
    <p>The frame may retain one spare image for offline display for less than 55 minutes. Stored bytes can remain until overwritten or erased. The visible image remains on ePaper even after power is disconnected.</p>
    <h2>Sharing and network services</h2><p>Google handles authorization and photo delivery. GitHub hosts firmware updates. Cloudflare serves this website. These providers may process connection details such as IP addresses. This site uses no advertising or analytics scripts. The project operator does not receive your Google Photos content through this site, sell it, or use it for advertising or model training.</p>
    <p>PhotoFrame’s use and transfer of information received from Google APIs follows the <a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>, including its Limited Use requirements.</p>
    <h2>Disconnecting and deleting data</h2><p>Remove PhotoFrame from your <a href="https://myaccount.google.com/connections">Google Account connections</a> to stop future access. Revocation does not erase the device or clear the screen. Before transferring the frame, replace the displayed image, erase its flash and remove any local credentials you no longer need.</p>${questions}`]],
  ["/terms", ["Terms of service", `<h1>Terms of service</h1><small>Effective December 27, 2026</small>
    <p class="lead">PhotoFrame is an independent personal project for displaying photos on your own ePaper device.</p>
    <h2>Using PhotoFrame</h2><p>Use only accounts, networks and photos you have permission to use. Follow Google’s terms and the rules of the network where you operate the frame. Consider who can see your display, particularly in a shared workplace.</p>
    <h2>Device and account security</h2><p>Keep your credentials and signing keys private. Install only firmware you trust. The installer writes to flash and may replace existing data. Back up important files before installation.</p>
    <h2>Availability</h2><p>This experimental software is provided as available without a guarantee of continuous operation. Google APIs, network access and device behavior may change. Keep your original photos backed up separately.</p>
    <h2>Stopping use</h2><p>You can stop using the software at any time. The <a href="${privacy}">privacy policy</a> explains how to revoke access and remove local data.</p>${questions}`]]
]);

// Keep navigation, type and color consistent across all three pages.
function render(title, body) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
  <title>${title === "PhotoFrame" ? title : title+" · PhotoFrame"}</title><link rel="icon" href="/logo.png">
  <style>
  *{box-sizing:border-box}body{margin:0;background:#fcf7ee;color:#222d37;font:17px/1.65 system-ui,sans-serif}
  header,main,footer{width:min(90%,1040px);margin:auto}header,footer,nav,.brand{display:flex;align-items:center;gap:20px;flex-wrap:wrap}
  header,footer{justify-content:space-between;padding:22px 0;font-size:15px}header{border-bottom:1px solid #dfd7cb}footer{border-top:1px solid #dfd7cb}
  a{color:#79392e;text-underline-offset:4px}a:hover{color:#a54728}.brand{font-weight:750;text-decoration:none;color:inherit;gap:11px;font-size:19px}
  .brand img{border-radius:11px}main{padding:clamp(32px,6vw,78px) 0}section,article{max-width:720px;margin:auto}
  .intro{display:grid;grid-template-columns:1.25fr 1fr;align-items:center;gap:6%;margin-bottom:70px}
  .intro img{width:100%;height:auto;border-radius:12%}small{font:bold 12px system-ui;color:#884d37;text-transform:uppercase;letter-spacing:.12em}
  h1,h2{font-family:Georgia,serif;font-weight:normal;line-height:1.08;letter-spacing:-.04em}
  h1{font-size:clamp(42px,7.4vw,82px);margin:12px 0 18px}h2{font-size:34px;margin:40px 0 12px}
  .lead{font-size:clamp(21px,2.5vw,27px);line-height:1.35}.cta{display:inline-block;background:#242f3b;color:white;border-radius:9px;padding:12px 20px;margin-top:12px;text-decoration:none}.cta:hover{color:#ffd6b9}
  @media(max-width:710px){.intro{display:flex;flex-direction:column-reverse;align-items:start;gap:24px;margin-bottom:36px}.intro img{width:144px}header,footer{gap:12px}nav{gap:14px}}
  </style></head><body><header><a class="brand" href="/"><img src="/logo.png" width="40" height="40" alt="">PhotoFrame</a>
  <nav><a href="${privacy}">Privacy</a><a href="${terms}">Terms</a></nav></header>
  <main>${title==="PhotoFrame"?body:"<article>"+body+"</article>"}</main>
  <footer><a href="${repo}">Source on GitHub ↗</a><a href="${privacy}">Privacy policy</a><a href="${terms}">Terms of service</a></footer></body></html>`;
}

export default {
  fetch(request) {
    const { pathname } = new URL(request.url);
    if (!["GET","HEAD"].includes(request.method)) return new Response(null,{status:405,headers:{Allow:"GET, HEAD"}});
    const image = pathname==="/logo.png" ? icon : pathname==="/frame.webp" ? hero : null;
    const page = pages.get(pathname.replace(/\/$/,"")||"/");
    if (!image && !page) return new Response("Page not found",{status:404});
    const type = image ? (image===icon?"image/png":"image/webp") : "text/html; charset=utf-8";
    const body = image ? Uint8Array.from(atob(image),c=>c.charCodeAt(0)) : render(...page);
    return new Response(request.method==="HEAD"?null:body,{headers:{
      "Content-Type":type,"X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
      "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'",
      "Cache-Control":"public, max-age=300"
    }});
  }
};
