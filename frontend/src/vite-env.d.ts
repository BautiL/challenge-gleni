/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_USER_ID?: string;
  readonly VITE_AGENT_PROFILE_NAME?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
