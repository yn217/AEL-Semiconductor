"""Selection event contract of docs/70 6.2 (token, context check, reveal planning).

Unspecified rules (candidate ordering priority, tie-breaks) are not invented:
candidates keep input order and unknown link kinds are reported as unknown.
"""

DIRECT, CANDIDATE, INDIRECT = "direct", "candidate", "indirect"


def tab_key(tab):
    key = (tab["artifactId"], tab["viewKind"], tab["snapshotId"], tab["profileId"])
    return key + (tab["instanceRef"],) if tab.get("instanceRef") else key


class SelectionCoordinator:
    def __init__(self, snapshot_id, profile_id):
        self.snapshot_id = snapshot_id
        self.profile_id = profile_id
        self.context_epoch = 0
        self._seq = 0
        self.selection = None
        self.related = []
        self.history = []

    def change_context(self, snapshot_id=None, profile_id=None):
        self.context_epoch += 1
        self.snapshot_id = snapshot_id or self.snapshot_id
        self.profile_id = profile_id or self.profile_id
        self.selection = None
        self.related = []
        return self.context_epoch

    def user_select(self, stable_id, source_pane):
        """Only a user event issues a token; the newest token wins."""
        self._seq += 1
        self.selection = {"token": self._seq, "contextEpoch": self.context_epoch,
                          "snapshotId": self.snapshot_id, "profileId": self.profile_id,
                          "stableId": stable_id, "sourcePane": source_pane}
        self.history.append(("select", stable_id))
        return dict(self.selection)

    def manual_scroll(self, pane_id):
        return None  # not a selection change: no token, no history

    def accepts(self, response):
        s = self.selection
        reasons = []
        if s is None:
            return False, ["no-selection"]
        if response.get("token") != s["token"]:
            reasons.append("token")
        if response.get("contextEpoch") != self.context_epoch:
            reasons.append("contextEpoch")
        if (response.get("snapshotId") != self.snapshot_id
                or response.get("profileId") != self.profile_id):
            reasons.append("snapshot/profile")
        return not reasons, reasons

    def resolve(self, response, panes):
        """response: {token,contextEpoch,snapshotId,profileId,links:[{paneId,tabKey,kind,target}]}
        panes: {paneId: {"tabKey":tuple, "follow":bool}}
        A rejected response changes nothing."""
        ok, reasons = self.accepts(response)
        if not ok:
            return {"status": "discarded", "reasons": reasons, "reveals": [], "related": self.related}
        by_pane = {}
        for link in response.get("links", []):
            by_pane.setdefault(link["paneId"], []).append(link)
        related, reveals, outcomes = [], [], {}
        for pane_id, pane in panes.items():
            if pane_id == self.selection["sourcePane"]:
                continue
            links = by_pane.get(pane_id, [])
            key = tuple(pane.get("tabKey") or ())
            current = len(key) >= 4 and key[2:4] == (self.snapshot_id, self.profile_id)
            tab_links = [l for l in links if current and tuple(l.get("tabKey") or ()) == key]
            related.extend(links)
            known = [l for l in tab_links if l["kind"] in (DIRECT, CANDIDATE, INDIRECT)]
            direct = [l for l in known if l["kind"] == DIRECT]
            if not links:
                outcomes[pane_id] = "missing"
            elif not tab_links:
                pinned = pane.get("pinned") is True and current and any(
                    l.get("kind") == DIRECT and tuple(l.get("tabKey") or ())[2:4] ==
                    (self.snapshot_id, self.profile_id) for l in links)
                outcomes[pane_id] = "pinned" if pinned else "tab-mismatch"
            elif len(known) != len(tab_links) or any(
                    not isinstance(l.get("target"), str) or not l["target"] for l in known):
                outcomes[pane_id] = "unknown"
            elif len(direct) > 1 or (direct and len({l["target"] for l in known}) > 1):
                outcomes[pane_id] = "ambiguous"
            elif len(direct) == 1:
                if not pane.get("follow", True):
                    outcomes[pane_id] = "follow-off"
                else:
                    outcomes[pane_id] = "reveal"
                    reveals.append({"paneId": pane_id, "target": direct[0]["target"],
                                    "token": self.selection["token"], "programmatic": True})
            else:
                outcomes[pane_id] = "candidate-only" if all(
                    l["kind"] == CANDIDATE for l in known) else "indirect-only"
        self.related = related
        return {"status": "accepted", "reasons": [], "reveals": reveals,
                "related": related, "outcomes": outcomes}

    def search(self, selection, index):
        """Trace lookup in an in-memory index {stableId: [link,...]}. Links keep the
        index order (no ordering priority is specified), and the response echoes the
        selection's token/context so resolve() can check it."""
        links = [dict(l) for l in index.get(selection["stableId"], [])]
        return {"token": selection["token"], "contextEpoch": selection["contextEpoch"],
                "snapshotId": selection["snapshotId"], "profileId": selection["profileId"],
                "links": links}

    def run(self, stable_id, source_pane, index, panes):
        """UserSelection -> token -> trace search -> resolve (context check, target panes, reveal)."""
        selection = self.user_select(stable_id, source_pane)
        return self.resolve(self.search(selection, index), panes)

    def reveal_event(self, reveal, user_initiated=False):
        """Programmatic reveals never re-enter user_select."""
        if not user_initiated:
            return None
        return self.user_select(reveal["target"], reveal["paneId"])
