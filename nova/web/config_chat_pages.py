"""Configuration by prompt, over the web: the two buttons on a draft card (``nova/config_chat.py`` keeps the rules).

``POST /api/chats/<cid>/drafts/<id>/propose`` files the draft as a proposal in the signed-in person's own name, after
checking again that they may and that the draft still fits what is in force; ``.../discard`` withdraws it. Both return
the updated card (the ``draft`` part). The agent that drafted it has no route here: only a person's session is let in.
"""

from __future__ import annotations

from ..hub import Denied
from .chat_pages import C

D = r"(?P<did>df-[0-9a-f]{12})"


class ConfigChatPages:
    def config_chat_routes(self, R) -> None:
        R("GET", rf"/api/chats/{C}/drafts/{D}", self.api_draft)
        R("POST", rf"/api/chats/{C}/drafts/{D}/propose", self.api_draft_propose)
        R("POST", rf"/api/chats/{C}/drafts/{D}/discard", self.api_draft_discard)

    @staticmethod
    def _filer(req) -> dict:
        me = req["me"]
        if me["kind"] != "person":
            raise Denied("only a person files or discards a drafted change")
        return me

    def api_draft(self, req, cid, did):
        from .. import config_chat
        return config_chat.get_part(self.hub, self.chat, self._filer(req), cid, did)

    def api_draft_propose(self, req, cid, did):
        from .. import config_chat
        note = self.body_json(req).get("note") or ""
        return config_chat.propose_draft(self.hub, self.chat, self._filer(req), cid, did, str(note))

    def api_draft_discard(self, req, cid, did):
        from .. import config_chat
        return config_chat.discard_draft(self.hub, self.chat, self._filer(req), cid, did)
