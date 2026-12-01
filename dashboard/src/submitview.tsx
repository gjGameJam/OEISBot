import { Component, useEffect, useRef, useState, type ReactNode } from "react";
import { describeError } from "./format";
import { fmtTime, useApi } from "./lib";
import { bfileCaption, bfileHref, canMark, closable, dataCaption, failure, fingerprint, gate, groupReviews, liveLine, newTermCount,
         noLineReason, oeisHref, shownBlocks, submittedNote, ticked, type Card, type ReviewLite, type Ticks } from "./submit";
import { Status } from "./views";

// The "To submit" page (item 58, Part B, slice 4): every result a person has still to submit, in one place.
//
// What binds here:
//  * The page submits nothing and sends nothing to oeis.org. "Open" is two ordinary links to oeis.org in new
//    tabs; the person pastes and presses OEIS's own Submit.
//  * Every string that can be copied, and every link, is the server's (oeisbot.submission): nothing is built
//    here from the program's text, a flag, a note or a name. Those are shown as text nodes and never copied.
//  * The two boxes are never ticked by the page, are forgotten on reload, are taken back when what they were
//    ticked for changes, and are stored nowhere. The method typed beside the second goes into the review's
//    note when the review is marked submitted.
//  * The three writes go to the server's three POST routes and nowhere else; a review is closed only by the
//    person pressing the button, and rejected only by pressing twice.
//  * What is enabled is decided in submit.ts (node tests it) from the newest card, and from `card.blocked`,
//    never from what this file chooses to show.

interface Row extends ReviewLite { a_number: string }

/** One of the three writes. The browser itself says which page sent it (`Sec-Fetch-Site`), which is what the
 *  server checks; a script cannot set that header, here or anywhere. Resolves to an error sentence or null. */
async function send(path: string, body: unknown): Promise<string | null> {
  try {
    const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return res.ok ? null : failure(res.status, await res.text());
  } catch (e) {
    return `The server could not be reached (${String(e)}).`;
  }
}

function Copy({ label, text, enabled, why }: { label: string; text: string | null; enabled: boolean; why: string }) {
  const [said, setSaid] = useState<string | null>(null);
  useEffect(() => {
    if (!said) return;
    const t = window.setTimeout(() => setSaid(null), 2500);
    return () => window.clearTimeout(t);
  }, [said]);
  const usable = enabled && text != null;
  const copy = () => {
    // no clipboard outside a secure context; the line is on the page to be selected by hand
    if (!navigator.clipboard) { setSaid("This browser offers no clipboard here: select the text instead"); return; }
    navigator.clipboard.writeText(text ?? "").then(() => setSaid("Copied"), () => setSaid("Could not copy: select the text instead"));
  };
  return (
    <div className="copyline">
      <div className="copyhead">
        <b>{label}</b>
        <button className="chip" disabled={!usable} onClick={copy}>Copy</button>
        <span className="muted" role="status">{said ?? (usable ? "" : why)}</span>
      </div>
      {/* shown whether or not it may be copied: reading it is part of deciding */}
      <pre className={`viewer line ${usable ? "" : "locked"}`}>{text ?? "(nothing to paste)"}</pre>
    </div>
  );
}

/** A card that cannot be drawn (a field of a shape this page does not expect) says so and leaves the rest of
 *  the dashboard standing. */
class CardBoundary extends Component<{ id: number; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <div className="review"><p className="error" role="alert">Review #{this.props.id} could not be drawn from what the server sent. Nothing is offered for it here.</p></div>
      : this.props.children;
  }
}

function SubmitCard({ id, refresh, onChanged }: { id: number; refresh: number; onChanged: () => void }) {
  const { data: card, error } = useApi<Card>(`/api/reviews/${id}/submission?v=${refresh}`);
  const [ticks, setTicks] = useState<Ticks>({ read: false, checked: false, method: "" });
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string[]>([]);          // the writes in flight: more than one can overlap
  const [failed, setFailed] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);       // Reject is pressed twice
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);

  // the ticks were for one program and one set of lines: when those change under the page, they are taken back
  const print = card ? fingerprint(card) : null;
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (print == null) return;
    if (seen.current != null && seen.current !== print) {
      setTicks({ read: false, checked: false, method: "" });
      setRejecting(false);
      setDone("What this card offers changed, so the two boxes were cleared: read it again.");
    }
    seen.current = print;
  }, [print]);

  if (error && !card) return <div className="review"><p className="error" role="alert">Could not load review #{id}: {describeError(error)}</p></div>;
  if (!card) return <div className="review"><span className="muted">Loading review #{id}…</span></div>;

  const stale = error != null;
  const g = gate(card, ticks, stale);
  const live = liveLine(card, (iso) => (iso ? fmtTime(iso) : "at an unknown time"));
  const working = busy.length > 0;
  const act = async (what: string, path: string, body: unknown, quiet = false) => {
    setBusy((b) => [...b, what]);
    if (!quiet) { setFailed(null); setDone(null); }
    const problem = await send(path, body);
    if (!alive.current) return;
    setBusy((b) => { const i = b.indexOf(what); return i < 0 ? b : [...b.slice(0, i), ...b.slice(i + 1)]; });
    // the tick's own write is a courtesy (it marks the review as being read): if the review had moved on
    // meanwhile, that is not something the person did wrong, and the refresh shows where it stands
    if (!quiet) { setFailed(problem); if (!problem && what === "check") setDone("Checked against oeis.org."); }
    onChanged();
  };
  const tick = (next: Ticks) => {
    setTicks(next);
    setRejecting(false);
    // both boxes ticked for the first time on a new review: it is being read, and says so. Not while another
    // write is in flight, and never for a review that is not `new`.
    if (ticked(next) && !ticked(ticks) && card.status === "new" && !working && !stale) {
      void act("reviewing", `/api/reviews/${id}/status`, { status: "reviewing" }, true);
    }
  };
  const entry = oeisHref(card.urls?.entry), edit = oeisHref(card.urls?.edit), help = oeisHref(card.urls?.bfile_help);
  const open = card.status === "new" || card.status === "reviewing";
  const why = g.reasons[0] ?? "";
  const count = newTermCount(card);
  const mayClose = closable(card) && !stale;
  const hasIndices = card.first_new_index != null && card.last_new_index != null;

  return (
    <div className={`review submit ${live.tone === "bad" ? "disagrees" : ""}`}>
      <div className="review-head">
        <span className="pill">{card.status ?? "unknown"}</span>
        {/* the link is the server's or there is none: an A-number that is not one is shown as text */}
        {entry ? <a href={entry} target="_blank" rel="noopener noreferrer" className="mono">{card.a_number}</a> : <span className="mono">{card.a_number}</span>}
        {card.name && <span className="secondary">{card.name}</span>}
        <span className="muted mono">review #{card.id}</span>
      </div>
      <div style={{ marginTop: 4 }}>
        <b>{count == null ? "New terms" : `${count} new term${count === 1 ? "" : "s"}`}{hasIndices ? `, a(${card.first_new_index})..a(${card.last_new_index})` : ""}</b>
        {card.program && <>{", from "}{card.program.origin ?? card.program.strategy}</>}{card.attempt_id != null && <>{", attempt #"}{card.attempt_id}</>}
        {card.stopped.mode && <span className="secondary">{" · stopped: "}{card.stopped.mode}{card.stopped.detail ? ` (${card.stopped.detail})` : ""}</span>}
      </div>
      {card.note && <div className="note"><b>Note: </b>{card.note}</div>}
      {stale && <div className="block">this card could not be refreshed ({describeError(error)}): it is the last answer that arrived, and nothing is offered from it</div>}

      {/* what blocks, then what should make a person hesitate, before anything that can be copied */}
      {shownBlocks(card).map((b, i) => <div className="block" key={i}>{b}</div>)}
      {card.flags.map((f, i) => (
        <div className="warn" key={i}>
          <span>{f.text}{f.quote != null && <> The entry says: <q>{f.quote}</q></>}</span>
        </div>
      ))}

      <div className={`liveline ${live.tone}`}>
        <span>{live.tone === "bad" ? "Disagrees: " : ""}{live.text}</span>
        <button className="chip" disabled={!card.live_available || working || stale} onClick={() => act("check", `/api/reviews/${id}/check`, {})}>
          {busy.includes("check") ? "Checking…" : "Check now"}
        </button>
        {mayClose && (
          <button className="chip" disabled={working} onClick={() => act("publish", `/api/reviews/${id}/publish`, { note: note.trim() || null })}>
            {busy.includes("publish") ? "Closing…" : "Close as published"}
          </button>
        )}
        {card.live_available === false && <span className="muted">Check now needs the migration (docs/operations.md).</span>}
      </div>
      {failed && <p className="error" role="alert">{failed}</p>}
      <p className="muted" role="status" style={{ margin: "4px 0 0", fontSize: 12.5 }}>{done ?? ""}</p>

      {card.program && (
        <details className="twin" open={open}>
          <summary>{card.program.file} ({card.program.strategy}{card.program.origin ? `, ${card.program.origin}` : ""}): read it until you can say why it computes this sequence</summary>
          {/* a text node: the program is an OEIS contributor's or a model's text, and is never copied from here */}
          <pre className="viewer">{card.program.text}</pre>
        </details>
      )}
      {card.new_terms.length > 0 && (
        <details className="twin">
          <summary>The {card.new_terms_total} new term{card.new_terms_total === 1 ? "" : "s"}{card.new_terms.length < card.new_terms_total ? ` (first ${card.new_terms.length} shown)` : ""}</summary>
          <pre className="viewer">{card.new_terms.map(([n, v]) => `${n} ${v}`).join("\n")}</pre>
        </details>
      )}

      {open && (
        <>
          <div className="ticks">
            <label><input type="checkbox" checked={ticks.read} onChange={(e) => tick({ ...ticks, read: e.target.checked })} />
              {" "}I have read and understand the program</label>
            <label><input type="checkbox" checked={ticks.checked} onChange={(e) => tick({ ...ticks, checked: e.target.checked })} />
              {" "}An independent check of the new terms was done, by this method:</label>
            <input type="text" className="method" value={ticks.method} maxLength={300} aria-label="How the independent check was done"
                   placeholder="e.g. a second program in another language, by another method"
                   onChange={(e) => tick({ ...ticks, method: e.target.value })} />
          </div>
          {g.reasons.length > 0 && <ul className="notes">{g.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}

          {card.data_line && (
            <>
              <Copy label="DATA" text={card.data_line.text} enabled={g.lines && card.data_line.text != null} why={why} />
              <p className="caption">{dataCaption(card.data_line)}</p>
            </>
          )}
          <Copy label="Extensions" text={card.e_line} enabled={g.signed} why={why || noLineReason(card, "e")} />
          <Copy label="Link line for the b-file" text={card.h_line} enabled={g.signed} why={why} />
          {card.h_line && <p className="caption">{bfileCaption(card)}</p>}

          <div className="filters" style={{ marginBottom: 6 }}>
            <b>{card.bfile.name}</b>
            {(["crlf", "lf"] as const).map((eol) => {
              const href = g.lines ? bfileHref(card, eol) : null;
              const size = card.bfile.downloads?.[eol]?.bytes;
              const text = `Download with ${eol.toUpperCase()} line endings${size != null ? ` (${size} bytes)` : ""}`;
              return href ? <a key={eol} className="chip" href={href} download>{text}</a>
                : <span key={eol} className="chip locked" aria-disabled="true">{text}</span>;
            })}
          </div>
          <p className="caption">
            Both end with the blank line OEIS requires. Which line ending the upload form wants is not settled: published b-files
            use LF, and the files this project writes on Windows are CRLF. If one is refused, use the other.
          </p>

          <div className="filters" style={{ marginBottom: 6 }}>
            <b>On oeis.org</b>
            {g.lines && edit ? <a className="chip" href={edit} target="_blank" rel="noopener noreferrer">Open the entry's edit page</a>
              : <span className="chip locked" aria-disabled="true">Open the entry's edit page</span>}
            {g.lines && help ? <a className="chip" href={help} target="_blank" rel="noopener noreferrer">Open the b-file page</a>
              : <span className="chip locked" aria-disabled="true">Open the b-file page</span>}
          </div>
          <p className="caption">These open oeis.org in new tabs. This page sends nothing there: paste the lines and press OEIS's own Submit.</p>
        </>
      )}

      {(open || mayClose) && (
        <div className="marks">
          <input type="text" value={note} maxLength={1500} aria-label="Note"
                 placeholder={open ? "Note (required to reject)" : "Note to add when closing (optional)"}
                 onChange={(e) => { setNote(e.target.value); setRejecting(false); }} />
          {open && (
            <>
              <button className="chip" disabled={working || !canMark(card, ticks, stale)}
                      onClick={() => { setRejecting(false); void act("submitted", `/api/reviews/${id}/status`, { status: "submitted", note: submittedNote(ticks, note) }); }}>
                {busy.includes("submitted") ? "Marking…" : "Mark submitted"}
              </button>
              <span className="muted">after you have submitted it on oeis.org</span>
              <span className="spacer" />
              {/* apart from Mark submitted, and pressed twice: a rejection cannot be undone from this page and
                  refuses every later review for the sequence */}
              {rejecting ? (
                <>
                  <button className="chip danger" disabled={working || !note.trim() || stale}
                          onClick={() => { setRejecting(false); void act("rejected", `/api/reviews/${id}/status`, { status: "rejected", note: note.trim() }); }}>
                    {busy.includes("rejected") ? "Rejecting…" : "Really reject: this is not a result"}
                  </button>
                  <button className="chip" onClick={() => setRejecting(false)}>Keep it</button>
                </>
              ) : (
                <button className="chip" disabled={working || !note.trim() || stale} onClick={() => setRejecting(true)}>Reject…</button>
              )}
            </>
          )}
        </div>
      )}
      {open && !note.trim() && <p className="caption">Rejecting needs a note that says why; it can only be undone at a console.</p>}
    </div>
  );
}

export function SubmitView() {
  const [refresh, setRefresh] = useState(0);
  const { data, error, loading } = useApi<{ rows: Row[]; migrated?: boolean }>(`/api/reviews?v=${refresh}`);
  const groups = groupReviews(data?.rows ?? []);
  const bump = () => setRefresh((n) => n + 1);
  const cards = (rows: Row[]) => rows.map((r) => (
    <CardBoundary key={r.id} id={r.id}><SubmitCard id={r.id} refresh={refresh} onChanged={bump} /></CardBoundary>
  ));
  const gone = groups.noLongerNew.length;
  return (
    <>
      <Status error={error} loading={loading} hasData={!!data} />
      <div className="card">
        <h2>To submit</h2>
        <p className="caption">
          Results that are waiting for you and have not been seen on oeis.org. Nothing here is submitted for you: OEIS does not
          take automated submissions or programs the submitter does not understand. Read the program, check the terms by a
          second method, then copy the lines into oeis.org's own forms. A result is closed only when you close it.
        </p>
        {data && data.migrated === false && (
          <div className="warn"><span>This database's reviews table has not been migrated, so no check against oeis.org can be stored and a review
            cannot be closed as published from here. Run <span className="mono">scripts/migrate_reviews_partB.py</span> once, with no daemon running.</span></div>
        )}
        {data && groups.toSubmit.length === 0 && (
          <div className="empty">{gone ? "Nothing else is waiting to be submitted; see below." : "Nothing is waiting to be submitted."}</div>
        )}
        {cards(groups.toSubmit)}
        {gone > 0 && (
          <details className="twin">
            <summary>{gone} result{gone === 1 ? " is" : "s are"} no longer new: oeis.org was seen to hold some or all of {gone === 1 ? "its" : "their"} terms</summary>
            {cards(groups.noLongerNew)}
          </details>
        )}
      </div>
      {groups.submitted.length > 0 && (
        <div className="card">
          <h2>Submitted, not yet closed</h2>
          <p className="caption">Marked submitted by you. Once a check sees the terms on oeis.org and a sync has brought them into the
            local mirror, close the review as published; until then its sequence is not drawn by any session.</p>
          {cards(groups.submitted)}
        </div>
      )}
    </>
  );
}
