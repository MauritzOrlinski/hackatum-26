import { createContext, useContext, useEffect, useState } from "react";

import { type Account, fetchAccount } from "./api";

interface AccountState {
  /** undefined while it is not known yet, null when nobody is signed in. */
  account: Account | null | undefined;
  /** Put in the account as the backend returned it after a change. */
  setAccount: (account: Account | null) => void;
  /** Ask the backend again, after something that changes rates or the portfolio. */
  refresh: () => void;
}

const AccountContext = createContext<AccountState>({
  account: undefined,
  setAccount: () => {},
  refresh: () => {},
});

/** Holds the signed-in account for every page, so that a quote on one shows on all. */
export function AccountProvider({ children }: { children: React.ReactNode }) {
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const refresh = () => {
    fetchAccount()
      .then(setAccount)
      .catch(() => setAccount(null));
  };
  useEffect(refresh, []);
  return (
    <AccountContext.Provider value={{ account, setAccount, refresh }}>
      {children}
    </AccountContext.Provider>
  );
}

export const useAccount = () => useContext(AccountContext);
