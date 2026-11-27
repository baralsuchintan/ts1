"use client";

import { useEffect, useMemo, useState } from "react";

const ACCOUNTS = [
  ["Office of the GC", [
    ["gc.sharma", "Ananya Sharma", "General Counsel", "All matters"],
  ]],
  ["Corporate & Commercial", [
    ["adv.rao", "Advait Rao", "Corporate Counsel", "MTR-017"],
    ["adv.nair", "Meera Nair", "Corporate Counsel", "MTR-031"],
  ]],
  ["Litigation & Disputes", [
    ["adv.khan", "Imran Khan", "Litigation Counsel", "MTR-031, MTR-044"],
    ["adv.iyer", "Lakshmi Iyer", "Litigation Counsel", "MTR-044"],
  ]],
  ["Compliance & Governance", [
    ["comp.deshpande", "Suresh Deshpande", "Compliance Officer", "MTR-023"],
    ["comp.bose", "Ritika Bose", "Compliance Officer", "None"],
  ]],
  ["Support", [
    ["para.sneha", "Sneha Kulkarni", "Paralegal", "MTR-017"],
  ]],
];

const BASE_PROMPTS = {
  general_counsel: [
    "How long do we keep an executed contract?",
    "What does Clause 12.1 say about limitation of liability?",
    "How many contracts are Under Review?",
    "What is our total exposure in open cases where we are the defendant?",
  ],
  corporate_counsel: [
    "What does Clause 12.1 say about limitation of liability?",
    "What is the contract approval matrix?",
    "How many contracts are Under Review?",
    "How quickly must a vendor tell us about a data leak?",
  ],
  litigation_counsel: [
    "What are the settlement approval limits?",
    "What does Section 12A require before a commercial suit?",
    "When do we issue a litigation hold?",
  ],
  compliance_officer: [
    "What is the insider-trading pre-clearance threshold?",
    "What gifts can staff accept?",
    "How long are pre-clearance logs kept?",
  ],
  paralegal: [
    "What does Clause 12.1 say about limitation of liability?",
    "What is the contract approval matrix?",
    "How long do we keep an executed contract?",
  ],
};

const MATTER_PROMPTS = {
  "MTR-017": {
    roles: ["corporate_counsel", "general_counsel"],
    text: "Summarise the Project Falcon due diligence red flags.",
  },
  "MTR-023": {
    roles: ["compliance_officer", "general_counsel"],
    text: "What does hotline complaint HBR-88421 allege?",
  },
  "MTR-031": {
    roles: ["litigation_counsel", "general_counsel"],
    text: "What is the claim figure in the Meridian arbitration?",
  },
  "MTR-044": {
    roles: ["litigation_counsel", "general_counsel"],
    text: "Which patent is in suit in the NovaGen matter?",
  },
};

function promptsFor(me) {
  const items = [...(BASE_PROMPTS[me.role] || [])];
  const ids = new Set((me.matters || []).map((item) => item.id));
  Object.entries(MATTER_PROMPTS).forEach(([matterId, prompt]) => {
    if (ids.has(matterId) && prompt.roles.includes(me.role)) items.push(prompt.text);
  });
  return items;
}

async function callApi(path, { token, body, method } = {}) {
  const response = await fetch(`/backend${path}`, {
    method: method || (body ? "POST" : "GET"),
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || `Request failed (${response.status})`;
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return data;
}

function labelFor(type) {
  return type === "sql_rag" ? "SQL RAG" : "Hybrid RAG";
}

export default function HomePage() {
  const [token, setToken] = useState("");
  const [me, setMe] = useState(null);
  const [username, setUsername] = useState("adv.rao");
  const [password, setPassword] = useState("demo@123");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const saved = sessionStorage.getItem("counselbot_token");
    if (!saved) {
      setReady(true);
      return;
    }
    callApi("/me", { token: saved })
      .then((profile) => {
        setToken(saved);
        setMe(profile);
      })
      .catch(() => sessionStorage.removeItem("counselbot_token"))
      .finally(() => setReady(true));
  }, []);

  const suggestions = useMemo(() => (me ? promptsFor(me) : []), [me]);

  async function login(nextUser, nextPassword) {
    setError("");
    setBusy(true);
    try {
      const profile = await callApi("/login", {
        body: { username: nextUser, password: nextPassword },
      });
      sessionStorage.setItem("counselbot_token", profile.token);
      setToken(profile.token);
      setMe(profile);
      setMessages([]);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function logout() {
    sessionStorage.removeItem("counselbot_token");
    setToken("");
    setMe(null);
    setMessages([]);
  }

  async function ask(text) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    setQuestion("");
    setError("");
    setMessages((current) => [...current, { from: "user", text: trimmed }]);
    setBusy(true);
    try {
      const data = await callApi("/chat", { token, body: { question: trimmed } });
      setMessages((current) => [
        ...current,
        {
          from: "bot",
          text: data.answer,
          sources: data.sources || [],
          retrieval_type: data.retrieval_type,
          access_status: data.access_status,
        },
      ]);
    } catch (err) {
      setMessages((current) => [
        ...current,
        { from: "bot", text: err.message, access_status: "error" },
      ]);
    } finally {
      setBusy(false);
    }
  }

  if (!ready) return null;

  if (!me) {
    return (
      <main className="login">
        <section className="login-brand">
          <div>
            <p className="eyebrow">Veridian Industries · Legal Hub</p>
            <h1>CounselBot</h1>
            <p>
              Ask in ordinary language. Answers stay inside your role and the
              matters you are staffed on. A walled file is simply not there.
            </p>
          </div>
          <p className="brand-note">Fictional training material. Not legal advice. Password for every demo account: demo@123</p>
        </section>
        <section className="login-panel">
          <h2>Sign in</h2>
          <p className="lede">Use a demo account. Same-role pairs see different matters.</p>
          <form
            className="manual"
            onSubmit={(event) => {
              event.preventDefault();
              login(username, password);
            }}
          >
            <input value={username} onChange={(event) => setUsername(event.target.value)} aria-label="Username" />
            <input value={password} onChange={(event) => setPassword(event.target.value)} aria-label="Password" type="password" />
            <button type="submit" disabled={busy}>Enter</button>
          </form>
          {ACCOUNTS.map(([team, people]) => (
            <div key={team}>
              <div className="team">{team}</div>
              <div className="accounts">
                {people.map(([id, name, role, matters]) => (
                  <button key={id} className="account" type="button" onClick={() => login(id, "demo@123")}>
                    <strong>{name}</strong>
                    <em>{matters}</em>
                    <span>{role} · {id}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
          {error ? <p className="error">{error}</p> : null}
        </section>
      </main>
    );
  }

  const matterChips = me.matters.length
    ? me.matters
    : [{ id: "none", codename: "No walled matters" }];

  return (
    <main className="shell">
      <aside className="side">
        <div>
          <p className="eyebrow">Veridian Legal Hub</p>
          <h1>CounselBot</h1>
        </div>
        <div>
          <p className="who">{me.display_name}</p>
          <p className="teamline">{me.role_label} · {me.team}</p>
        </div>
        <div>
          <h3>Collections</h3>
          <div className="chips">
            {me.collections.map((name) => <span className="chip" key={name}>{name}</span>)}
          </div>
        </div>
        <div>
          <h3>Matters</h3>
          <div className="chips">
            {matterChips.map((item) => (
              <span className="chip quiet" key={item.id}>
                {item.codename}{item.id !== "none" && item.id !== "*" ? ` · ${item.id}` : ""}
              </span>
            ))}
          </div>
        </div>
        <button className="ghost" type="button" onClick={logout}>Sign out</button>
      </aside>
      <section className="main">
        <header className="top">
          <div>
            <h1>Ask the Hub</h1>
            <p>Signed in as {me.username}. Identity is taken from your session, not from the question.</p>
          </div>
        </header>
        <div className="thread">
          {messages.length === 0 ? (
            <div className="empty">
              <h2>What do you need from the file?</h2>
              <p>Citations stay attached to document answers. Analytical questions use the registers you are allowed to see.</p>
            </div>
          ) : null}
          {messages.map((message, index) => (
            <article key={index} className={`bubble ${message.from} ${message.access_status || ""}`}>
              <div className="body">{message.text}</div>
              {message.from === "bot" && message.retrieval_type ? (
                <div className="meta">
                  <span className="pill">{labelFor(message.retrieval_type)}</span>
                  {message.access_status === "role_restricted" ? <span className="pill warn">Role restricted</span> : null}
                  {message.access_status === "no_accessible_results" ? <span className="pill quiet">Nothing in your documents</span> : null}
                </div>
              ) : null}
              {message.sources && message.sources.length > 0 ? (
                <ul className="sources">
                  {message.sources.map((source, sourceIndex) => (
                    <li key={sourceIndex}>
                      <span>
                        <strong className="doc">{source.source_document}</strong>
                        <span className="sec"> · {source.section_title}</span>
                      </span>
                      <span className="col">{source.collection}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </article>
          ))}
        </div>
        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            ask(question);
          }}
        >
          <div className="suggestions">
            {suggestions.map((item) => (
              <button key={item} type="button" onClick={() => ask(item)}>{item}</button>
            ))}
          </div>
          <div className="row">
            <textarea
              value={question}
              placeholder="Ask about a clause, a policy, or a figure in the registers"
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  ask(question);
                }
              }}
            />
            <button className="send" type="submit" disabled={busy}>{busy ? "Looking" : "Ask"}</button>
          </div>
        </form>
      </section>
    </main>
  );
}
