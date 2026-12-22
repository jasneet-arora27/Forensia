import { useSyncExternalStore } from "react";

const AUTH_CHANGE = "forensia-auth-change";

export function getAuthToken() {
  return localStorage.getItem("token");
}

export function setAuthToken(token: string | null) {
  if (token) localStorage.setItem("token", token);
  else localStorage.removeItem("token");
  window.dispatchEvent(new Event(AUTH_CHANGE));
}

function subscribe(listener: () => void) {
  window.addEventListener(AUTH_CHANGE, listener);
  window.addEventListener("storage", listener);
  return () => {
    window.removeEventListener(AUTH_CHANGE, listener);
    window.removeEventListener("storage", listener);
  };
}

export function useAuthToken() {
  return useSyncExternalStore(subscribe, getAuthToken);
}

export async function authFetch(url: string, options?: RequestInit, token = getAuthToken()) {
  const headers = new Headers(options?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(url, { ...options, headers });
  if (response.status === 401 && token === getAuthToken()) setAuthToken(null);
  return response;
}
