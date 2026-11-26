type DeletionAuth = {
  storageKey?: string;
  getSession?: () => Promise<{data: {session: {user: {id: string}} | null}}>;
  signOut(options: {scope: "local"}): Promise<unknown>;
};
export function clearDeletedAccount(auth: DeletionAuth, stores?: Storage[], owner?: string | null): Promise<void>;
