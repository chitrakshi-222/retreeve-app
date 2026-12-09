import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import aiService from "../api/ai_service";

const STATUS_STYLE = {
  strong: { label: "Strong", cls: "bg-green-100 text-green-800 ring-1 ring-green-300" },
  needs_revision: { label: "Needs revision", cls: "bg-red-100 text-red-800 ring-1 ring-red-300" },
  not_assessed: { label: "Not assessed", cls: "bg-gray-100 text-gray-700 ring-1 ring-gray-300" },
};

const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);

export default function Insights() {
  const navigate = useNavigate();
  const [recs, setRecs] = useState([]);
  const [recMessage, setRecMessage] = useState("");
  const [mastery, setMastery] = useState(null);
  const [gaps, setGaps] = useState({ gaps: [], not_assessed: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // prerequisite editor
  const [selectedTopic, setSelectedTopic] = useState("");
  const [prereqs, setPrereqs] = useState([]);
  const [newPrereq, setNewPrereq] = useState("");
  const [prereqError, setPrereqError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const [r, m, g] = await Promise.all([
        aiService.getRecommendations(5),
        aiService.getMastery(),
        aiService.getKnowledgeGaps(),
      ]);
      setRecs(r.recommendations || []);
      setRecMessage(r.message || "");
      setMastery(m);
      setGaps(g);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const loadPrereqs = useCallback(async (topicId) => {
    if (!topicId) return setPrereqs([]);
    try {
      const res = await aiService.getPrerequisites(topicId);
      setPrereqs(res.prerequisites);
    } catch (e) {
      setPrereqError(e.message);
    }
  }, []);

  useEffect(() => {
    loadPrereqs(selectedTopic);
  }, [selectedTopic, loadPrereqs]);

  const feedback = async (rec, action) => {
    try {
      await aiService.sendRecommendationFeedback(rec.id, action);
      if (action === "start") return navigate(rec.action.url);
      await load();
    } catch (e) {
      setError(e.message);
    }
  };

  const addPrereq = async () => {
    setPrereqError("");
    try {
      const res = await aiService.addPrerequisite(selectedTopic, newPrereq);
      setPrereqs(res.prerequisites);
      setNewPrereq("");
      load();
    } catch (e) {
      setPrereqError(e.message);
    }
  };

  const removePrereq = async (id) => {
    const res = await aiService.removePrerequisite(selectedTopic, id);
    setPrereqs(res.prerequisites);
    load();
  };

  if (loading) return <div className="p-6">Loading your insights...</div>;

  const topics = mastery?.topics || [];
  const summary = mastery?.summary;

  return (
    <div className="p-6 min-h-screen bg-gray-50 space-y-8">
      <h1 className="text-2xl font-bold">Learning Insights</h1>
      {error && <p className="text-red-600">{error}</p>}

      {/* Recommended next */}
      <section>
        <h2 className="text-xl font-semibold mb-3">Recommended next</h2>
        {recs.length === 0 ? (
          <p className="text-gray-600">{recMessage || "Nothing to recommend right now. Great job!"}</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {recs.map((rec) => (
              <div key={rec.topic_id} className="bg-white rounded-xl shadow-md p-5 border border-[#dcd3c4]">
                <div className="flex justify-between items-start gap-2">
                  <h3 className="font-semibold text-lg text-[#3b5d42]">{rec.title}</h3>
                  <span className="text-xs bg-yellow-100 text-yellow-800 px-2 py-1 rounded-full whitespace-nowrap">
                    Priority {Math.round(rec.score * 100)}%
                  </span>
                </div>
                <p className="text-sm text-gray-700 mt-2">{rec.reason}</p>
                <p className="text-xs text-gray-500 mt-2">
                  ~{rec.estimated_minutes} min · Difficulty: {rec.difficulty}
                </p>
                <div className="flex flex-wrap gap-2 mt-4">
                  <button onClick={() => feedback(rec, "start")}
                    className="px-3 py-1 rounded-lg bg-[#3b5d42] text-white text-sm hover:opacity-90">
                    Start
                  </button>
                  <button onClick={() => feedback(rec, "saved")}
                    className="px-3 py-1 rounded-lg bg-gray-100 text-sm hover:bg-gray-200">
                    Save for later
                  </button>
                  <button onClick={() => feedback(rec, "not_relevant")}
                    className="px-3 py-1 rounded-lg bg-gray-100 text-sm hover:bg-gray-200">
                    Not relevant
                  </button>
                  <button onClick={() => feedback(rec, "completed")}
                    className="px-3 py-1 rounded-lg bg-gray-100 text-sm hover:bg-gray-200">
                    Completed
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Knowledge status */}
      <section>
        <h2 className="text-xl font-semibold mb-3">Knowledge status</h2>
        {summary && (
          <p className="text-sm text-gray-600 mb-3">
            {summary.strong} strong · {summary.needs_revision} need revision · {summary.not_assessed} not assessed
            (mastery below {pct(mastery.low_threshold)} needs revision)
          </p>
        )}
        {topics.length === 0 ? (
          <p className="text-gray-600">Add a topic and take a quiz to see your mastery here.</p>
        ) : (
          <div className="bg-white rounded-xl shadow-md divide-y">
            {topics.map((t) => {
              const s = STATUS_STYLE[t.status];
              return (
                <div key={t.topic_id} className="p-4 flex flex-wrap justify-between items-center gap-2">
                  <div>
                    <p className="font-medium">{t.title}</p>
                    <p className="text-xs text-gray-500">
                      {t.status === "not_assessed"
                        ? "No quiz taken yet"
                        : `${t.evidence_count} questions answered · last assessed ${new Date(t.last_assessed_at).toLocaleDateString()} · recent: ${t.recent_scores.map((x) => pct(x)).join(", ")}`}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-sm font-semibold">{pct(t.mastery)}</span>
                    <span className={`text-xs px-2 py-1 rounded-full ${s.cls}`}>{s.label}</span>
                    <button onClick={() => navigate(`/quiz?topic=${t.topic_id}`)}
                      className="text-sm text-blue-600 hover:underline">
                      Quiz
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Knowledge gaps */}
      <section>
        <h2 className="text-xl font-semibold mb-3">Detected knowledge gaps</h2>
        {gaps.gaps.length === 0 ? (
          <p className="text-gray-600">No gaps detected yet.</p>
        ) : (
          <div className="space-y-3">
            {gaps.gaps.map((g, i) => (
              <div key={i} className="bg-white rounded-xl shadow-md p-4 border-l-4 border-red-300">
                <p className="font-semibold">{g.title}</p>
                <p className="text-sm text-gray-700">{g.reason}</p>
                <button onClick={() => navigate(g.action.url)}
                  className="mt-2 text-sm text-blue-600 hover:underline">
                  {g.action.label}
                </button>
              </div>
            ))}
          </div>
        )}
        {gaps.not_assessed.length > 0 && (
          <p className="text-sm text-gray-500 mt-3">
            Not assessed yet: {gaps.not_assessed.map((t) => t.title).join(", ")}
          </p>
        )}
      </section>

      {/* Prerequisites */}
      <section>
        <h2 className="text-xl font-semibold mb-1">Topic prerequisites</h2>
        <p className="text-sm text-gray-600 mb-3">
          Tell Retreeve which topic should be learned first (for example Statistics before Machine Learning).
          This lets it spot prerequisite gaps.
        </p>
        <div className="bg-white rounded-xl shadow-md p-4 space-y-3">
          <select value={selectedTopic} onChange={(e) => setSelectedTopic(e.target.value)}
            className="border p-2 rounded w-full md:w-1/2">
            <option value="">Choose a topic...</option>
            {topics.map((t) => (<option key={t.topic_id} value={t.topic_id}>{t.title}</option>))}
          </select>
          {selectedTopic && (
            <>
              <p className="text-sm font-medium">Requires first:</p>
              {prereqs.length === 0 ? (
                <p className="text-sm text-gray-500">No prerequisites set.</p>
              ) : (
                <ul className="text-sm space-y-1">
                  {prereqs.map((p) => (
                    <li key={p.id} className="flex items-center gap-3">
                      {p.title}
                      <button onClick={() => removePrereq(p.id)} className="text-red-600 text-xs hover:underline">
                        remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <div className="flex gap-2">
                <select value={newPrereq} onChange={(e) => setNewPrereq(e.target.value)} className="border p-2 rounded">
                  <option value="">Add a prerequisite...</option>
                  {topics.filter((t) => t.topic_id !== selectedTopic).map((t) => (
                    <option key={t.topic_id} value={t.topic_id}>{t.title}</option>
                  ))}
                </select>
                <button onClick={addPrereq} disabled={!newPrereq}
                  className="px-3 py-1 rounded-lg bg-[#3b5d42] text-white text-sm disabled:opacity-50">
                  Add
                </button>
              </div>
              {prereqError && <p className="text-red-600 text-sm">{prereqError}</p>}
            </>
          )}
        </div>
      </section>
    </div>
  );
}
