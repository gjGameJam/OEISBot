// The "To submit" page's decisions, with no imports so that node can test them (item 58, Part B, slice 4).
//
// What the page may offer is decided on the server (oeisbot.submission): `blocked` says the lines are not
// safe to paste, `live_fresh` says the result may be called unpublished. This module only turns those, and
// the two boxes a person ticks, into what is enabled and what is said. It never builds a line, a URL or a
// file: every string that can be copied or opened comes from the card as the server sent it.

export interface LiveAnswer { state: string; last_index: number | null; checked_at: string | null; stale: boolean | null }
export interface DataLine {
  state: string; text: string | null; chars: number; included: number; total: number; new_included: number; new_total: number;
  published_chars: number; guide_chars: number; limit_chars: number;
}
export interface Card {
  id: number; a_number: string; status: string | null; note: string | null; name: string | null;
  attempt_id: number | null; first_new_index: number | null; last_new_index: number | null;
  flags: { kind: string; text: string; quote?: string }[]; blocked: string[];
  live: LiveAnswer | null; live_available: boolean; live_fresh: boolean;
  stopped: { mode: string | null; detail: string | null };
  program: { file: string; language: string; text: string; origin: string | null; strategy: string | null } | null;
  oeis_name: string | null; name_is_placeholder: boolean; name_problem: string | null;
  urls: { entry: string; edit: string; bfile_help: string } | null;
  offset: number | null; known_count: number | null; new_terms: [number, string][]; new_terms_total: number;
  data_line: DataLine | null; e_line: string | null; h_line: string | null;
  bfile: {
    name: string; artifact_eol: string | null; artifact_ends_with_blank_line: boolean; artifact_bytes: number;
    first_index: number | null; last_index: number | null; terms: number; same_terms_as_data: boolean | null;
    downloads: Record<string, { bytes: number; sha256: string }> | null;
  };
}
export interface ReviewLite { id: number; status: string; live_state: string | null }

export interface Ticks { read: boolean; checked: boolean; method: string }

/** Which reviews the page shows, and where. `toSubmit`: waiting for a person, with a result that disagrees
 *  with oeis.org first (it is the one that must not be missed). `noLongerNew`: new or reviewing, but the
 *  stored check saw some or all of the terms published; not listed among the cards, counted in a line that
 *  opens them, so that nothing disappears without a word. `submitted`: marked submitted and not yet closed.
 *  Rejected and published reviews are the Review inbox's. */
export function groupReviews<R extends ReviewLite>(rows: readonly R[]): { toSubmit: R[]; noLongerNew: R[]; submitted: R[] } {
  const open = rows.filter((r) => r.status === "new" || r.status === "reviewing");
  const gone = (r: R) => r.live_state === "live" || r.live_state === "partly_live";
  const first = (r: R) => (r.live_state === "disagrees" ? 0 : 1);
  return {
    toSubmit: open.filter((r) => !gone(r)).sort((a, b) => first(a) - first(b) || a.id - b.id),
    noLongerNew: open.filter(gone).sort((a, b) => a.id - b.id),
    // a submitted result that oeis.org now disagrees with is the first thing to see here too
    submitted: rows.filter((r) => r.status === "submitted").sort((a, b) => first(a) - first(b) || a.id - b.id),
  };
}

/** How many new terms a review covers, from its own two indices: the card's list is empty while anything
 *  blocks it, and "? new terms" is not what a blocked card should say. null when the indices are not numbers. */
export function newTermCount(card: Pick<Card, "first_new_index" | "last_new_index">): number | null {
  const { first_new_index: first, last_new_index: last } = card;
  return Number.isInteger(first) && Number.isInteger(last) && (last as number) >= (first as number) ? (last as number) - (first as number) + 1 : null;
}

/** The blocks worth showing as blocks. On a review that is not open the server's first reason is only its
 *  status ("this review is `submitted`, not waiting to be submitted"), which the card's own pill already
 *  says; shown in red it read as a fault. Every other reason is kept, whatever the status. */
export function shownBlocks(card: Pick<Card, "blocked" | "status">): string[] {
  const open = card.status === "new" || card.status === "reviewing";
  // ... and likewise "every new term already published": for a review already submitted that is the news it
  // was waiting for, and the line beside the Close button says it.
  return open ? card.blocked : card.blocked.filter((b) => !/^this review is `[a-z]+`, not waiting to be submitted$/.test(b)
    && !b.startsWith("the last check against oeis.org found every new term of this result already published"));
}

/** Both boxes count as ticked only with a method written beside the second: "independent check done" with no
 *  word about how is the tick that costs nothing. */
export function ticked(t: Ticks): boolean {
  return t.read && t.checked && hasWords(t.method);
}

/** A method is something written: at least one letter or digit, not spaces or a character that does not show. */
export function hasWords(text: string): boolean {
  return /[\p{L}\p{N}]/u.test(text);
}

/** What a person's ticks were about: the program they read and the lines and files they are about to use. When
 *  any of it changes under the page (the folder edited, the name file changed, the server restarted on another
 *  database), the ticks are for something else and the page takes them back. */
export function fingerprint(card: Card): string {
  const d = card.bfile.downloads;
  return JSON.stringify([card.id, card.a_number, card.program?.text ?? null, card.data_line?.text ?? null, card.e_line, card.h_line,
                         d?.crlf?.sha256 ?? null, d?.lf?.sha256 ?? null]);
}

export interface Gate {
  /** DATA, the b-file downloads and the links to oeis.org */
  lines: boolean;
  /** the two lines that carry the user's name */
  signed: boolean;
  /** why not, in the order a person should deal with them; empty when everything is enabled */
  reasons: string[];
}

/** What the card enables. Nothing while the server blocks it, whatever is ticked; nothing until both boxes
 *  are ticked; and the two signed lines only once there is a name to sign them with, because a line that
 *  says "Your Name" pasted into OEIS is worse than no line. */
export function gate(card: Card, t: Ticks, stale = false): Gate {
  const reasons: string[] = [];
  // a card that could not be refreshed is the last answer that arrived, perhaps from before something changed
  // on the server: it enables nothing until an answer arrives again
  if (stale) reasons.push("This card could not be refreshed: what is shown is the last answer that arrived, and nothing is offered from it");
  if (card.blocked.length) reasons.push(`${card.blocked.length === 1 ? "One thing blocks" : `${card.blocked.length} things block`} this result (listed above)`);
  if (!t.read) reasons.push("Tick that you have read and understand the program");
  if (!t.checked) reasons.push("Tick that an independent check was done");
  else if (!hasWords(t.method)) reasons.push("Say how the independent check was done");
  const lines = !stale && card.blocked.length === 0 && ticked(t);
  if (lines && card.name_is_placeholder) {
    reasons.push(card.name_problem ?? "No OEIS name is set (data/oeis_name.txt), so the two signed lines are not offered");
  }
  return { lines, signed: lines && !card.name_is_placeholder, reasons };
}

/** The sentence under the DATA line: which of its four states it is in, in words a person can act on. */
export function dataCaption(d: DataLine): string {
  const terms = (n: number) => `${n} term${n === 1 ? "" : "s"}`;
  if (d.state === "fits") return `All ${terms(d.total)}, ${d.chars} characters (the guide is about ${d.guide_chars}).`;
  if (d.state === "cut") {
    return `Cut at the ${d.guide_chars}-character guide: ${terms(d.included)} of ${d.total}, ${d.chars} characters, ` +
      `${d.new_included} of the ${d.new_total} new. The rest are in the b-file.`;
  }
  if (d.state === "over_guide") {
    return `Over the ${d.guide_chars}-character guide: ${d.chars} characters, with ${d.new_included} of the ${d.new_total} new ` +
      `(the published terms alone are ${d.published_chars}). Under the ${d.limit_chars} limit; decide how many DATA should gain, ` +
      `and if you paste fewer, change the extensions line to match.`;
  }
  return `DATA is not to be changed: not one new term fits under ${d.limit_chars} characters ` +
    `(the published terms are ${d.published_chars}). The ${d.new_total} new ${d.new_total === 1 ? "term goes" : "terms go"} in the b-file only.`;
}

/** Whether "Close as published" is offered: the stored check says live, and the review is one a person still
 *  has to close. The server decides again when the button is pressed (how fresh the answer is, the mirror). */
export function closable(card: Pick<Card, "live" | "status">): boolean {
  return card.live?.state === "live" && (card.status === "new" || card.status === "reviewing" || card.status === "submitted");
}

/** Whether "Mark submitted" is offered: on an open review, with both boxes ticked. Not held back by `blocked`:
 *  the mark records what the person did on oeis.org, and a card blocked because its check has gone stale since
 *  then must not stop that from being written down. */
export function canMark(card: Pick<Card, "status">, t: Ticks, stale = false): boolean {
  return !stale && (card.status === "new" || card.status === "reviewing") && ticked(t);
}

/** Why there is no extensions line or link line to copy when nothing blocks the card, or "" when there is one. */
export function noLineReason(card: Pick<Card, "data_line">, which: "e" | "h"): string {
  if (which === "e" && card.data_line && card.data_line.new_included === 0) return "DATA gains no new term, so there is no extensions line";
  return "";
}

/** The sentences under the link line. An entry that already has a b-file is told to edit its link line and is
 *  never told that uploading is optional: skip the upload there and the old file stays, with the new range
 *  claimed for it. */
export function bfileCaption(card: Pick<Card, "flags" | "bfile">): string {
  if (card.flags.some((f) => f.kind === "entry_has_bfile")) {
    return "The entry already has a b-file: upload this one in its place, and edit the entry's existing link line to this range; do not add a second.";
  }
  const base = "Without a link line nobody sees an uploaded b-file.";
  return card.bfile.same_terms_as_data
    ? `${base} This b-file holds the same terms as DATA, and oeis.org serves one like it by itself, so uploading is optional; if you do not upload, do not paste the link line.`
    : base;
}

export interface LiveLine { tone: "ok" | "warn" | "bad" | "idle"; text: string }

/** What the stored check against oeis.org says, and how much to lean on it. "Not yet published" is said only
 *  for a fresh `still_new`; a time is always given, because it is an answer as of then and not as of now. */
export function liveLine(card: Pick<Card, "live" | "live_available" | "live_fresh">, when: (iso: string | null) => string): LiveLine {
  if (card.live_available == null) {
    // a server from before the live check: it sends no such field, and "not migrated" would be a guess
    return { tone: "idle", text: "This server is older than this page and says nothing about a check against oeis.org: restart the dashboard." };
  }
  if (!card.live_available) {
    return { tone: "idle", text: "This database cannot store a check against oeis.org yet (the reviews table has not been migrated). " +
      "Open the entry yourself before submitting." };
  }
  const live = card.live;
  if (!live) return { tone: "warn", text: "Not checked against oeis.org yet." };
  const at = `checked ${when(live.checked_at)}`;
  if (live.state === "disagrees") return { tone: "bad", text: `A live term differs from this result, or the offset changed (${at}).` };
  if (live.state === "live") return { tone: "warn", text: `All of these terms are on oeis.org already (${at}).` };
  if (live.state === "partly_live") {
    return { tone: "warn", text: `Some of these terms are on oeis.org already` +
      `${live.last_index != null ? `, up to a(${live.last_index})` : ""} (${at}).` };
  }
  if (card.live_fresh) return { tone: "ok", text: `Not on oeis.org as of the last check (${at}). A draft waiting in someone else's queue would not show.` };
  return { tone: "warn", text: `Was not on oeis.org when last checked, but that was ${when(live.checked_at)}: check again.` };
}

/** The note written when a review is marked submitted: how the independent check was done, then whatever
 *  the person typed. The method is the one thing the page knows that the row does not. */
export function submittedNote(t: Ticks, typed: string): string {
  const parts = [`independent check: ${t.method.trim()}`, typed.trim()].filter((p) => p.length > 0);
  return parts.join("\n");
}

/** A failed request as one sentence: FastAPI's `{"detail": ...}` when the body is that, the status otherwise.
 *  The detail of a 422 is a list of what was wrong with each field. */
export function failure(status: number, body: string): string {
  try {
    const answer = JSON.parse(body) as { detail?: unknown; reason?: unknown; holder?: unknown };
    // "Check now" while something else holds the writers' lock: the server says who, and the page says what
    // that means for the person, not what a console would be told
    if (answer.reason === "lock_held") {
      return answer.holder === "daemon"
        ? "The daemon is running and holds the writers' lock: it checks every open review once a night, so this one will be checked tonight."
        : `Another command (${typeof answer.holder === "string" ? answer.holder : "unknown"}) is running and holds the writers' lock: try again when it has finished.`;
    }
    const detail = answer.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      const said = detail.map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : "")).filter(Boolean);
      if (said.length) return said.join("; ");
    }
  } catch { /* not JSON: fall through */ }
  return `The server answered ${status}.`;
}

/** The download link for a b-file: the server's own route, with the hash the card gave, so that what is
 *  saved is what the card described. null while downloads are not offered. */
export function bfileHref(card: Pick<Card, "id" | "bfile">, eol: "crlf" | "lf"): string | null {
  const d = card.bfile.downloads?.[eol];
  if (!Number.isInteger(card.id) || card.id < 1 || (eol !== "crlf" && eol !== "lf")) return null;
  return d && /^[0-9a-f]{64}$/.test(d.sha256) ? `/api/reviews/${card.id}/bfile?eol=${eol}&expect=${d.sha256}` : null;
}

/** A link to oeis.org from the card, or null for anything that is not one: the page opens nothing else. */
export function oeisHref(url: string | null | undefined): string | null {
  return typeof url === "string" && /^https:\/\/oeis\.org\/[A-Za-z0-9?=/.]*$/.test(url) ? url : null;
}
