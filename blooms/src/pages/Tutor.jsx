import React, { useCallback, useEffect, useRef, useState } from "react";
import aiService from "../api/ai_service";

const MODES = [
  { value: "ask", label: "Ask a question", placeholder: "Ask something about your material..." },
  { value: "explain", label: "Explain simply", placeholder: "Paste a passage or name a concept to explain..." },
  { value: "summarize", label: "Summarize", placeholder: "Summarize the selected documents" },
  { value: "outline", label: "Study outline", placeholder: "Make a study outline" },
  { value: "flashcards", label: "Flashcards", placeholder: "Make flashcards from the selected documents" },
];

const STATUS_BADGE = {
  ready: "bg-green-100 text-green-800",
  processing: "bg-yellow-100 text-yellow-800",
  failed: "bg-red-100 text-red-800",
};

export default function Tutor() {
  const [docs, setDocs] = useState([]);
  const [selected, setSelected] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [docError, setDocError] = useState("");

  const [conversations, setConversations] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [mode, setMode] = useState("ask");
  const [allowGeneral, setAllowGeneral] = useState(false);
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState("");
  const bottomRef = useRef(null);

  const loadDocs = useCallback(async () => {
    try {
      const res = await aiService.listDocuments();
      setDocs(res.documents);
    } catch (e) {
      setDocError(e.message);
    }
  }, []);

  const loadConversations = useCallback(async () => {
    try {
      const res = await aiService.listConversations();
      setConversations(res.conversations);
    } catch {
      /* the history list is optional */
    }
  }, []);

  useEffect(() => {
    loadDocs();
    loadConversations();
  }, [loadDocs, loadConversations]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const toggle = (id) =>
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const onUpload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setDocError("");
    setUploading(true);
    try {
      const res = await aiService.uploadDocument(file);
      if (res.document.status === "ready") setSelected((prev) => [...prev, res.document.id]);
      await loadDocs();
    } catch (err) {
      setDocError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const onDelete = async (doc) => {
    if (!window.confirm(`Delete "${doc.filename}"? Its saved search data will be removed too.`)) return;
    try {
      await aiService.deleteDocument(doc.id);
      setSelected((prev) => prev.filter((x) => x !== doc.id));
      await loadDocs();
      if (conversationId) openConversation(conversationId);
    } catch (err) {
      setDocError(err.message);
    }
  };

  const onRetry = async (doc) => {
    setDocError("");
    try {
      await aiService.reprocessDocument(doc.id);
    } catch (err) {
      setDocError(err.message);
    }
    loadDocs();
  };

  const openConversation = async (id) => {
    try {
      const res = await aiService.getConversation(id);
      setConversationId(id);
      setMessages(res.messages);
      setChatError("");
    } catch (e) {
      setChatError(e.message);
    }
  };

  const newChat = () => {
    setConversationId(null);
    setMessages([]);
    setChatError("");
  };

  const deleteChat = async (id) => {
    if (!window.confirm("Delete this conversation?")) return;
    await aiService.deleteConversation(id);
    if (id === conversationId) newChat();
    loadConversations();
  };

  const send = async () => {
    const placeholder = MODES.find((m) => m.value === mode).placeholder;
    const message = text.trim() || (mode !== "ask" && mode !== "explain" ? placeholder : "");
    if (!message || sending) return;
    if (selected.length === 0) {
      setChatError("Select at least one ready document first.");
      return;
    }
    setChatError("");
    setSending(true);
    setMessages((prev) => [...prev, { id: `tmp-${Date.now()}`, role: "user", content: message, sources: [] }]);
    setText("");
    try {
      const res = await aiService.chat({
        message,
        mode,
        conversation_id: conversationId,
        document_ids: selected,
        allow_general: allowGeneral,
      });
      setConversationId(res.conversation.id);
      setMessages((prev) => [...prev, res.message]);
      loadConversations();
    } catch (err) {
      setChatError(err.message);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="p-6 min-h-screen bg-gray-50 grid grid-cols-1 lg:grid-cols-3 gap-6">
      {/* Left: documents + history */}
      <div className="space-y-6 lg:col-span-1">
        <div className="bg-white rounded-xl shadow-md p-4">
          <h2 className="text-lg font-semibold mb-2">Your documents</h2>
          <label className="inline-block cursor-pointer px-3 py-2 rounded-lg bg-[#3b5d42] text-white text-sm hover:opacity-90">
            {uploading ? "Uploading and reading..." : "Upload PDF or TXT"}
            <input type="file" accept=".pdf,.txt,application/pdf,text/plain" className="hidden"
              onChange={onUpload} disabled={uploading} />
          </label>
          <p className="text-xs text-gray-500 mt-1">Up to 10 MB, text-based PDFs only (not scanned images).</p>
          {docError && <p className="text-red-600 text-sm mt-2">{docError}</p>}
          <ul className="mt-3 space-y-2">
            {docs.length === 0 && <li className="text-sm text-gray-500">No documents yet.</li>}
            {docs.map((d) => (
              <li key={d.id} className="border rounded-lg p-2 text-sm">
                <label className="flex items-start gap-2">
                  <input type="checkbox" disabled={d.status !== "ready"} checked={selected.includes(d.id)}
                    onChange={() => toggle(d.id)} className="mt-1" />
                  <span className="flex-1 break-words">{d.filename}</span>
                  <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS_BADGE[d.status]}`}>{d.status}</span>
                </label>
                {d.status === "failed" && <p className="text-xs text-red-600 mt-1">{d.error_message}</p>}
                <div className="flex gap-3 mt-1 text-xs">
                  {d.status === "ready" && (
                    <a href={aiService.documentFileUrl(d.id)} target="_blank" rel="noreferrer"
                      className="text-blue-600 hover:underline">Open</a>
                  )}
                  {d.status === "failed" && (
                    <button onClick={() => onRetry(d)} className="text-blue-600 hover:underline">Try again</button>
                  )}
                  <button onClick={() => onDelete(d)} className="text-red-600 hover:underline">Delete</button>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="bg-white rounded-xl shadow-md p-4">
          <div className="flex justify-between items-center mb-2">
            <h2 className="text-lg font-semibold">Chat history</h2>
            <button onClick={newChat} className="text-sm text-blue-600 hover:underline">New chat</button>
          </div>
          <ul className="space-y-1">
            {conversations.length === 0 && <li className="text-sm text-gray-500">No conversations yet.</li>}
            {conversations.map((c) => (
              <li key={c.id} className={`flex justify-between gap-2 text-sm rounded px-2 py-1 ${c.id === conversationId ? "bg-gray-100" : ""}`}>
                <button onClick={() => openConversation(c.id)} className="text-left truncate hover:underline">{c.title}</button>
                <button onClick={() => deleteChat(c.id)} className="text-red-600 text-xs hover:underline">delete</button>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Right: chat */}
      <div className="lg:col-span-2 bg-white rounded-xl shadow-md p-4 flex flex-col min-h-[70vh]">
        <h1 className="text-xl font-bold mb-3">AI Tutor</h1>
        <div className="flex-1 overflow-y-auto space-y-4 pr-1 max-h-[60vh]">
          {messages.length === 0 && (
            <p className="text-gray-500 text-sm">
              Select a document on the left, then ask a question. Answers come from your own material and show
              the page they were found on.
            </p>
          )}
          {messages.map((m) => (
            <div key={m.id} className={m.role === "user" ? "text-right" : ""}>
              <div className={`inline-block max-w-[90%] text-left rounded-xl px-4 py-2 whitespace-pre-wrap ${
                m.role === "user" ? "bg-[#3b5d42] text-white" : "bg-gray-100"}`}>
                {m.content}
              </div>
              {m.role === "assistant" && (
                <div className="mt-1 text-xs text-gray-600">
                  {m.sufficient === false && (
                    <p className="text-amber-700">
                      The uploaded material may not contain enough information for a full answer.
                    </p>
                  )}
                  {m.sources?.length > 0 && (
                    <div className="flex flex-wrap gap-2 mt-1">
                      <span>Sources:</span>
                      {m.sources.map((s) => (
                        <a key={s.n} href={aiService.documentFileUrl(s.document_id, s.page)} target="_blank"
                          rel="noreferrer" title={s.snippet}
                          className="px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 hover:underline">
                          {s.filename}{s.page ? `, p. ${s.page}` : ""}
                        </a>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          {sending && <p className="text-sm text-gray-500">Thinking...</p>}
          <div ref={bottomRef} />
        </div>

        {chatError && <p className="text-red-600 text-sm mt-2">{chatError}</p>}
        <div className="mt-3 space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <select value={mode} onChange={(e) => setMode(e.target.value)} className="border p-2 rounded text-sm">
              {MODES.map((m) => (<option key={m.value} value={m.value}>{m.label}</option>))}
            </select>
            <label className="text-xs text-gray-600 flex items-center gap-1">
              <input type="checkbox" checked={allowGeneral} onChange={(e) => setAllowGeneral(e.target.checked)} />
              Also allow clearly-labelled general knowledge
            </label>
          </div>
          <div className="flex gap-2">
            <input value={text} onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && send()}
              placeholder={MODES.find((m) => m.value === mode).placeholder}
              className="flex-1 border p-2 rounded" />
            <button onClick={send} disabled={sending}
              className="px-4 py-2 rounded-lg bg-yellow-400 font-semibold hover:bg-yellow-500 disabled:opacity-50">
              Send
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
