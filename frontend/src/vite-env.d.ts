/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Address of the API, for builds that are not served by it (the browser extension). */
  readonly VITE_API_BASE?: string;
  /** "extension" in the browser extension's build. */
  readonly VITE_TARGET?: string;
  /** The Chrome Web Store listing, once there is one. */
  readonly VITE_CHROME_STORE_URL?: string;
}
