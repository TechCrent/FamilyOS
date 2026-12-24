"use client";

import { createContext, useContext, useState, type ReactNode } from "react";

const ToastContext = createContext<(message: string) => void>(() => {});

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<string | null>(null);
  return (
    <ToastContext.Provider value={setMessage}>
      {children}
      {message ? (
        <div className="ui-toast" role="status">
          <p style={{ margin: "0 0 8px" }}>{message}</p>
          <button className="ui-btn secondary" type="button" onClick={() => setMessage(null)}>Dismiss</button>
        </div>
      ) : null}
    </ToastContext.Provider>
  );
}
