import assert from "node:assert/strict";
import { test } from "node:test";
import { bfileCaption, bfileHref, canMark, closable, dataCaption, failure, fingerprint, gate, groupReviews, hasWords, liveLine,
         newTermCount, noLineReason, oeisHref, shownBlocks, submittedNote, ticked, type Card, type DataLine } from "../src/submit.ts";

const SHA = "16d52c28d7ddf3b1668b756eef2c1edadb67c7846c0a2c77b07d483e4f72782d";

function card(over: Partial<Card> = {}): Card {
  return {
    id: 1, a_number: "A385331", status: "new", note: null, name: "a(1) = 1 and ...", attempt_id: 139,
    first_new_index: 25, last_new_index: 42, flags: [], blocked: [],
    live: { state: "still_new", last_index: null, checked_at: "2026-11-26T03:00:00+00:00", stale: false },
    live_available: true, live_fresh: true, stopped: { mode: "infeasible", detail: "..." },
    program: { file: "program.gp", language: "gp", text: "a(n) = n;", origin: "A385331 %o (PARI) block 1", strategy: "pari:a(n)" },
    oeis_name: "Grant Example", name_is_placeholder: false, name_problem: null,
    urls: { entry: "https://oeis.org/A385331", edit: "https://oeis.org/edit?seq=A385331", bfile_help: "https://oeis.org/SubmitB.html" },
    offset: 1, known_count: 24, new_terms: [[25, "174443251"]], new_terms_total: 18,
    data_line: null, e_line: "a(25)-a(42) from _Grant Example_, Nov 26 2026", h_line: "_Grant Example_, <a ...>",
    bfile: { name: "b385331.txt", artifact_eol: "crlf", artifact_ends_with_blank_line: false, artifact_bytes: 310,
             first_index: 1, last_index: 42, terms: 42, same_terms_as_data: true,
             downloads: { crlf: { bytes: 312, sha256: SHA }, lf: { bytes: 269, sha256: SHA.replace("1", "2") } } },
    ...over,
  };
}

const BOTH = { read: true, checked: true, method: "a second program in Python" };
const when = (iso: string | null) => `at ${iso}`;

test("reviews are grouped, and a disagreement comes first", () => {
  const rows = [
    { id: 1, status: "new", live_state: "still_new" }, { id: 2, status: "reviewing", live_state: null },
    { id: 3, status: "new", live_state: "disagrees" }, { id: 4, status: "new", live_state: "live" },
    { id: 5, status: "reviewing", live_state: "partly_live" }, { id: 6, status: "submitted", live_state: "live" },
    { id: 7, status: "rejected", live_state: null }, { id: 8, status: "published", live_state: "live" },
    { id: 9, status: "submitted", live_state: "still_new" }, { id: 10, status: "submitted", live_state: "disagrees" },
  ];
  const g = groupReviews(rows);
  assert.deepEqual(g.toSubmit.map((r) => r.id), [3, 1, 2]);
  assert.deepEqual(g.noLongerNew.map((r) => r.id), [4, 5]);
  assert.deepEqual(g.submitted.map((r) => r.id), [10, 6, 9]);
  // every open or submitted review is in exactly one group, and no closed one is in any
  const shown = [...g.toSubmit, ...g.noLongerNew, ...g.submitted].map((r) => r.id).sort();
  assert.deepEqual(shown, [1, 10, 2, 3, 4, 5, 6, 9]);
  assert.deepEqual(groupReviews([]), { toSubmit: [], noLongerNew: [], submitted: [] });
  assert.deepEqual(rows.map((r) => r.id), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);        // the caller's rows are not reordered
});

test("both boxes need ticking, and the second needs a method", () => {
  assert.equal(ticked(BOTH), true);
  assert.equal(ticked({ ...BOTH, read: false }), false);
  assert.equal(ticked({ ...BOTH, checked: false }), false);
  assert.equal(ticked({ ...BOTH, method: "   " }), false);
  assert.equal(ticked({ ...BOTH, method: "" }), false);
});

test("nothing is enabled until both boxes are ticked", () => {
  assert.deepEqual(gate(card(), BOTH), { lines: true, signed: true, reasons: [] });
  const none = gate(card(), { read: false, checked: false, method: "" });
  assert.deepEqual([none.lines, none.signed], [false, false]);
  assert.deepEqual(none.reasons, ["Tick that you have read and understand the program", "Tick that an independent check was done"]);
  const noMethod = gate(card(), { read: true, checked: true, method: " " });
  assert.deepEqual([noMethod.lines, noMethod.reasons], [false, ["Say how the independent check was done"]]);
  assert.equal(gate(card(), { ...BOTH, read: false }).lines, false);
});

test("a blocked card enables nothing, whatever is ticked", () => {
  const g = gate(card({ blocked: ["the local mirror already has terms up to a(30) ..."] }), BOTH);
  assert.deepEqual([g.lines, g.signed], [false, false]);
  assert.deepEqual(g.reasons, ["One thing blocks this result (listed above)"]);
  assert.equal(gate(card({ blocked: ["a", "b"] }), BOTH).reasons[0], "2 things block this result (listed above)");
});

test("the signed lines wait for a name, and say which file", () => {
  const g = gate(card({ name_is_placeholder: true, oeis_name: null }), BOTH);
  assert.deepEqual([g.lines, g.signed], [true, false]);
  assert.match(g.reasons[0], /No OEIS name is set \(data\/oeis_name\.txt\)/);
  const bad = gate(card({ name_is_placeholder: true, name_problem: "oeis_name.txt is empty" }), BOTH);
  assert.deepEqual(bad.reasons, ["oeis_name.txt is empty"]);
  // not ticked: the name is not yet the reason
  assert.equal(gate(card({ name_is_placeholder: true }), { ...BOTH, read: false }).reasons.length, 1);
});

const line = (over: Partial<DataLine>): DataLine => ({
  state: "fits", text: "1, 2", chars: 191, included: 42, total: 42, new_included: 18, new_total: 18, published_chars: 97,
  guide_chars: 260, limit_chars: 500, ...over,
});

test("the DATA line's four states each get their own sentence", () => {
  assert.equal(dataCaption(line({})), "All 42 terms, 191 characters (the guide is about 260).");
  assert.equal(dataCaption(line({ state: "cut", included: 21, total: 40, chars: 250, new_included: 11, new_total: 30 })),
    "Cut at the 260-character guide: 21 terms of 40, 250 characters, 11 of the 30 new. The rest are in the b-file.");
  const over = dataCaption(line({ state: "over_guide", chars: 292, new_included: 1, new_total: 1, published_chars: 250 }));
  assert.match(over, /^Over the 260-character guide: 292 characters, with 1 of the 1 new \(the published terms alone are 250\)\./);
  assert.match(over, /change the extensions line to match\.$/);
  assert.equal(dataCaption(line({ state: "none", text: null, new_total: 1, published_chars: 502 })),
    "DATA is not to be changed: not one new term fits under 500 characters (the published terms are 502). The 1 new term goes in the b-file only.");
  assert.match(dataCaption(line({ state: "none", text: null, new_total: 18, published_chars: 502 })), /The 18 new terms go in the b-file only\.$/);
  assert.equal(dataCaption(line({ total: 1 })), "All 1 term, 191 characters (the guide is about 260).");
});

test("not yet published is said only for a fresh answer, and always with its time", () => {
  assert.deepEqual(liveLine(card(), when), { tone: "ok",
    text: "Not on oeis.org as of the last check (checked at 2026-11-26T03:00:00+00:00). A draft waiting in someone else's queue would not show." });
  const stale = liveLine(card({ live_fresh: false, live: { state: "still_new", last_index: null, checked_at: "x", stale: true } }), when);
  assert.deepEqual(stale, { tone: "warn", text: "Was not on oeis.org when last checked, but that was at x: check again." });
  assert.deepEqual(liveLine(card({ live: null, live_fresh: false }), when), { tone: "warn", text: "Not checked against oeis.org yet." });
  assert.equal(liveLine(card({ live: null, live_available: false, live_fresh: false }), when).tone, "idle");
  assert.match(liveLine(card({ live_available: false }), when).text, /has not been migrated/);
});

test("what oeis.org was seen to hold is said plainly", () => {
  const live = (state: string, last_index: number | null) => liveLine(card({ live_fresh: false, live: { state, last_index, checked_at: "t", stale: false } }), when);
  assert.deepEqual(live("disagrees", null), { tone: "bad", text: "A live term differs from this result, or the offset changed (checked at t)." });
  assert.deepEqual(live("live", 42), { tone: "warn", text: "All of these terms are on oeis.org already (checked at t)." });
  assert.equal(live("partly_live", 30).text, "Some of these terms are on oeis.org already, up to a(30) (checked at t).");
  assert.equal(live("partly_live", null).text, "Some of these terms are on oeis.org already (checked at t).");
  // a state the page does not know is never read as "not published"
  assert.equal(live("something_new", null).tone, "warn");
});

test("the submitted note carries the method first", () => {
  assert.equal(submittedNote(BOTH, "  sent 2026-12-01 "), "independent check: a second program in Python\nsent 2026-12-01");
  assert.equal(submittedNote(BOTH, "   "), "independent check: a second program in Python");
});

test("a failed request is one sentence", () => {
  assert.equal(failure(409, '{"detail": "review #1 is `rejected`; it is moved ..."}'), "review #1 is `rejected`; it is moved ...");
  assert.equal(failure(422, '{"detail": [{"msg": "String should have at most 2000 characters", "loc": ["body", "note"]}, {"msg": "x"}]}'),
    "String should have at most 2000 characters; x");
  assert.equal(failure(500, "Internal Server Error"), "The server answered 500.");
  assert.equal(failure(502, '{"detail": 5}'), "The server answered 502.");
  assert.equal(failure(422, '{"detail": []}'), "The server answered 422.");
  assert.equal(failure(404, ""), "The server answered 404.");
});

test("a download link is the server's route with the hash the card gave, or nothing", () => {
  assert.equal(bfileHref(card(), "crlf"), `/api/reviews/1/bfile?eol=crlf&expect=${SHA}`);
  assert.equal(bfileHref(card(), "lf"), `/api/reviews/1/bfile?eol=lf&expect=${SHA.replace("1", "2")}`);
  const none = card();
  none.bfile.downloads = null;
  assert.equal(bfileHref(none, "crlf"), null);
  const odd = card();
  odd.bfile.downloads = { crlf: { bytes: 1, sha256: "abc&eol=lf" }, lf: { bytes: 1, sha256: SHA.toUpperCase() } };
  assert.equal(bfileHref(odd, "crlf"), null);
  assert.equal(bfileHref(odd, "lf"), null);
});

test("only a link to oeis.org is opened", () => {
  assert.equal(oeisHref("https://oeis.org/edit?seq=A385331"), "https://oeis.org/edit?seq=A385331");
  assert.equal(oeisHref("https://oeis.org/SubmitB.html"), "https://oeis.org/SubmitB.html");
  for (const bad of ["http://oeis.org/A385331", "https://oeis.org.evil.example/", "https://evil.example/oeis.org/", "javascript:alert(1)",
                     "https://oeis.org/A1#x", "https://oeis.org/a b", "//oeis.org/A1", "https://oeis.org@evil.example/", "", null, undefined]) {
    assert.equal(oeisHref(bad as string | null | undefined), null, String(bad));
  }
});

test("a blocked card still says how many new terms it is about", () => {
  // seen in the browser pass: the card's own list is empty while anything blocks it, and the head read "? new terms"
  assert.equal(newTermCount(card({ new_terms: [], new_terms_total: 0 })), 18);
  assert.equal(newTermCount({ first_new_index: 25, last_new_index: 25 }), 1);
  assert.equal(newTermCount({ first_new_index: -1, last_new_index: 1 }), 3);
  for (const [first, last] of [[null, 42], [25, null], [43, 42], [2.5, 4]] as [number | null, number | null][]) {
    assert.equal(newTermCount({ first_new_index: first, last_new_index: last }), null);
  }
});

test("a closed review's own status is not shown as a block, and every other reason is", () => {
  const status = "this review is `submitted`, not waiting to be submitted";
  assert.deepEqual(shownBlocks({ status: "submitted", blocked: [status] }), []);
  assert.deepEqual(shownBlocks({ status: "submitted", blocked: [status, "the last check against oeis.org found a live term that differs ..."] }),
    ["the last check against oeis.org found a live term that differs ..."]);
  const seen = "the last check against oeis.org found every new term of this result already published: there is nothing left to submit, and the review can be closed";
  assert.deepEqual(shownBlocks({ status: "submitted", blocked: [status, seen] }), []);        // the news it was waiting for
  assert.deepEqual(shownBlocks({ status: "reviewing", blocked: [seen] }), [seen]);            // for an open one it is a block
  // on an open review nothing is ever hidden, that sentence included
  assert.deepEqual(shownBlocks({ status: "reviewing", blocked: [status, "x"] }), [status, "x"]);
  assert.deepEqual(shownBlocks({ status: "new", blocked: ["b385331.txt skips an index between a(1) and a(3)"] }), ["b385331.txt skips an index between a(1) and a(3)"]);
  assert.deepEqual(shownBlocks({ status: null, blocked: ["this review is `None`, not waiting to be submitted"] }), ["this review is `None`, not waiting to be submitted"]);
});

// ---- after the page's review (2026-11-25) --------------------------------------------------------------------

test("a method is words, not spaces or a character that does not show", () => {
  for (const blank of ["", "   ", "\u200b", "\u200b \u200d", "...", "-"]) assert.equal(hasWords(blank), false, JSON.stringify(blank));
  for (const said of ["x", "Sage", "2", "\u00e9", "\u4e2d"]) assert.equal(hasWords(said), true, said);
  assert.equal(ticked({ ...BOTH, method: "\u200b" }), false);
  assert.deepEqual(gate(card(), { ...BOTH, method: "\u200b" }).reasons, ["Say how the independent check was done"]);
});

test("a card that could not be refreshed enables nothing, whatever it says and whatever is ticked", () => {
  const g = gate(card(), BOTH, true);
  assert.deepEqual([g.lines, g.signed], [false, false]);
  assert.match(g.reasons[0], /^This card could not be refreshed: what is shown is the last answer that arrived/);
  assert.equal(canMark(card(), BOTH, true), false);
  assert.deepEqual(gate(card(), BOTH, false), { lines: true, signed: true, reasons: [] });
});

test("the reasons come in the order a person deals with them", () => {
  const g = gate(card({ blocked: ["x"], name_is_placeholder: true }), { read: false, checked: false, method: "" });
  assert.deepEqual(g.reasons, ["One thing blocks this result (listed above)", "Tick that you have read and understand the program",
                               "Tick that an independent check was done"]);
  // blocked and ticked, with no name: the name is not yet the reason, because no line is offered at all
  assert.deepEqual(gate(card({ blocked: ["x"], name_is_placeholder: true }), BOTH).reasons, ["One thing blocks this result (listed above)"]);
});

test("enabling reads every block, also the ones a closed review does not show", () => {
  const status = "this review is `submitted`, not waiting to be submitted";
  const c = card({ status: "submitted", blocked: [status] });
  assert.deepEqual(shownBlocks(c), []);
  assert.equal(gate(c, BOTH).lines, false);
});

test("the ticks are for one program and one set of lines", () => {
  const print = fingerprint(card());
  assert.equal(fingerprint(card()), print);
  const program = card().program!;
  for (const changed of [card({ program: { ...program, text: "a(n) = n+1;" } }), card({ e_line: "a(25)-a(41) from _Grant Example_, Nov 26 2026" }),
                         card({ h_line: "x" }), card({ id: 2 }), card({ a_number: "A000001" }), card({ program: null }),
                         card({ data_line: line({ text: "1, 2, 3" }) })]) {
    assert.notEqual(fingerprint(changed), print);
  }
  const rehashed = card();
  rehashed.bfile.downloads = { crlf: { bytes: 312, sha256: "0".repeat(64) }, lf: rehashed.bfile.downloads!.lf };
  assert.notEqual(fingerprint(rehashed), print);
  // what the ticks are not about does not take them back: a note, a flag, the stored check, the status
  for (const same of [card({ note: "x" }), card({ status: "reviewing" }), card({ live: null, live_fresh: false }), card({ blocked: ["x"] })]) {
    assert.equal(fingerprint(same), print);
  }
});

test("close is offered for a review seen live that someone still has to close", () => {
  const seen = { state: "live", last_index: 42, checked_at: "t", stale: false };
  for (const status of ["new", "reviewing", "submitted"]) assert.equal(closable({ live: seen, status }), true, status);
  for (const status of ["rejected", "published", "something", null]) assert.equal(closable({ live: seen, status }), false, String(status));
  for (const state of ["still_new", "partly_live", "disagrees"]) assert.equal(closable({ live: { ...seen, state }, status: "submitted" }), false, state);
  assert.equal(closable({ live: null, status: "submitted" }), false);
});

test("mark submitted needs the two boxes and an open review, and is not held back by a block", () => {
  assert.equal(canMark({ status: "new" }, BOTH), true);
  assert.equal(canMark({ status: "reviewing" }, BOTH), true);
  assert.equal(canMark(card({ blocked: ["this result has not been checked against oeis.org within the last day: ..."] }), BOTH), true);
  assert.equal(canMark({ status: "new" }, { ...BOTH, read: false }), false);
  assert.equal(canMark({ status: "new" }, { ...BOTH, method: " " }), false);
  for (const status of ["submitted", "rejected", "published", null]) assert.equal(canMark({ status }, BOTH), false, String(status));
});

test("an entry that already has a b-file is never told that uploading is optional", () => {
  const has = bfileCaption(card({ flags: [{ kind: "entry_has_bfile", text: "..." }] }));
  assert.match(has, /^The entry already has a b-file: upload this one in its place/);
  assert.doesNotMatch(has, /optional/);
  const same = bfileCaption(card());
  assert.match(same, /uploading is optional; if you do not upload, do not paste the link line\.$/);
  const more = card();
  more.bfile.same_terms_as_data = false;
  assert.equal(bfileCaption(more), "Without a link line nobody sees an uploaded b-file.");
});

test("a missing line says why", () => {
  assert.equal(noLineReason(card({ data_line: line({ state: "none", text: null, new_included: 0 }) }), "e"),
    "DATA gains no new term, so there is no extensions line");
  assert.equal(noLineReason(card({ data_line: line({}) }), "e"), "");
  assert.equal(noLineReason(card({ data_line: line({ state: "none", new_included: 0 }) }), "h"), "");
  assert.equal(noLineReason(card({ data_line: null }), "e"), "");
});

test("check now while the lock is held says what that means for the person", () => {
  assert.equal(failure(409, '{"detail": "`oeisbot review check` not started ...", "reason": "lock_held", "holder": "daemon"}'),
    "The daemon is running and holds the writers' lock: it checks every open review once a night, so this one will be checked tonight.");
  assert.equal(failure(409, '{"detail": "x", "reason": "lock_held", "holder": "sync"}'),
    "Another command (sync) is running and holds the writers' lock: try again when it has finished.");
  assert.match(failure(409, '{"detail": "x", "reason": "lock_held"}'), /^Another command \(unknown\)/);
  assert.equal(failure(409, '{"detail": "x", "reason": "something_else"}'), "x");
  assert.equal(failure(500, '{"detail": {"a": 1}}'), "The server answered 500.");
  assert.equal(failure(500, "<html><body>Internal Server Error</body></html>"), "The server answered 500.");
});

test("a server older than the page is not called unmigrated", () => {
  const old = card() as unknown as Record<string, unknown>;
  delete old.live_available;
  assert.match(liveLine(old as unknown as Card, when).text, /older than this page.*restart the dashboard/);
  assert.match(liveLine(card({ live_available: false }), when).text, /has not been migrated/);
});

test("a result is never called unpublished on a stale or unreadable answer", () => {
  for (const live of [{ state: "still_new", last_index: null, checked_at: null, stale: null }, { state: "still_new", last_index: null, checked_at: "t", stale: true }]) {
    const l = liveLine(card({ live, live_fresh: false }), when);
    assert.notEqual(l.tone, "ok");
    assert.doesNotMatch(l.text, /^Not on oeis\.org as of/);
  }
  const unknown = liveLine(card({ live: { state: "something_new", last_index: null, checked_at: "t", stale: false }, live_fresh: false }), when);
  assert.equal(unknown.text, "Was not on oeis.org when last checked, but that was at t: check again.");
});

test("a download link is not built for an id that is not one", () => {
  for (const id of [0, -1, 1.5, NaN, "1/../../x?" as unknown as number, null as unknown as number]) {
    assert.equal(bfileHref({ ...card(), id }, "crlf"), null, String(id));
  }
  const short = card();
  short.bfile.downloads = { crlf: { bytes: 1, sha256: "a".repeat(63) }, lf: { bytes: 1, sha256: "a".repeat(65) } };
  assert.equal(bfileHref(short, "crlf"), null);
  assert.equal(bfileHref(short, "lf"), null);
  assert.equal(bfileHref(card(), "cr" as "lf"), null);
  assert.equal(oeisHref("https://oeis.org/A385331\n"), null);
  assert.equal(oeisHref("https://oeis.org//evil.example/"), "https://oeis.org//evil.example/");      // still oeis.org's own host
});

test("groups: a disagreement leads whatever the status, and what the page does not know is in none", () => {
  const g = groupReviews([{ id: 5, status: "reviewing", live_state: "disagrees" }, { id: 2, status: "new", live_state: "odd" },
                          { id: 9, status: "archived", live_state: null }, { id: 1, status: "new", live_state: null }]);
  assert.deepEqual(g.toSubmit.map((r) => r.id), [5, 1, 2]);
  assert.deepEqual([g.noLongerNew.length, g.submitted.length], [0, 0]);
});

test("the two things a person types fit in the note the server takes", () => {
  // the method field takes 300 characters and the note field 1500; with the prefix and the line break
  // the note is under the server's 2000
  assert.ok(submittedNote({ ...BOTH, method: "m".repeat(300) }, "n".repeat(1500)).length <= 2000);
});
