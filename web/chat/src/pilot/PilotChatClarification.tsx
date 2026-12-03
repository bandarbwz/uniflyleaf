const activeKey = "uniflyleaf-pilot-active-chat";
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

export type Clarification = {
 clarification_reason?: "student_audience" | "audience_confirmation" | "programme" | "programme_ambiguous";
};

export function rememberActiveChat(university: string, conversation: string | null) {
 try {
  if (conversation && uuid.test(conversation)) {
   sessionStorage.setItem(activeKey, JSON.stringify({university, conversation}));
  } else {
   sessionStorage.removeItem(activeKey);
  }
 } catch { /* History is still available when tab storage is disabled. */ }
}

export function ownedActiveChat(university: string, conversations: {id: string}[]): string | null {
 try {
  const saved = JSON.parse(sessionStorage.getItem(activeKey) || "null");
  if (saved?.university === university && typeof saved.conversation === "string" && uuid.test(saved.conversation)
      && conversations.some(row => row.id === saved.conversation)) return saved.conversation;
 } catch { /* Ignore unavailable or invalid tab state. */ }
 rememberActiveChat(university, null);
 return null;
}

const continueLabels = {
 en: ["Continue after updating my academic profile", "Continue after my student status is confirmed"],
 ar: ["متابعة بعد تحديث ملفي الأكاديمي", "متابعة بعد تأكيد صفتي الدراسية"],
 ms: ["Teruskan selepas mengemas kini profil akademik saya", "Teruskan selepas status pelajar saya disahkan"],
 zh: ["更新学业资料后继续", "学生身份确认后继续"],
};

export function ClarificationContinuation({context, language, busy, resume}: {
 context?: Clarification; language?: string; busy: boolean; resume: () => void;
}) {
 // The student can answer the audience question in the existing composer.
 if (context?.clarification_reason === "student_audience") return null;
 const labels = continueLabels[language as keyof typeof continueLabels] ?? continueLabels.en;
 return <button className="pilot-control" disabled={busy} type="button" onClick={resume}>
  {labels[context?.clarification_reason === "audience_confirmation" ? 1 : 0]}
 </button>;
}
