import React, { createContext, useCallback, useContext, useState } from 'react';

type Kind = 'ok' | 'error';
interface ToastItem {
  id: number;
  message: string;
  kind: Kind;
}

const Ctx = createContext<(message: string, kind?: Kind) => void>(() => {});

/** Small confirmation messages that disappear on their own: "Link copied", "Incident confirmed", "Could not send". */
export const useToast = () => useContext(Ctx);

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [items, setItems] = useState<ToastItem[]>([]);

  const toast = useCallback((message: string, kind: Kind = 'ok') => {
    const id = Date.now() + Math.random();
    setItems((cur) => [...cur.slice(-3), { id, message, kind }]);
    setTimeout(() => setItems((cur) => cur.filter((t) => t.id !== id)), kind === 'error' ? 6000 : 3500);
  }, []);

  return (
    <Ctx.Provider value={toast}>
      {children}
      <div className="no-print fixed bottom-4 right-4 z-[1000] flex flex-col gap-2 items-end" role="status" aria-live="polite">
        {items.map((t) => (
          <div
            key={t.id}
            className={`px-3.5 py-2 text-sm shadow-lg border-l-4 bg-[#14181F] text-white max-w-sm ${t.kind === 'error' ? 'border-[#D12B1F]' : 'border-[#FFC20E]'}`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
};
