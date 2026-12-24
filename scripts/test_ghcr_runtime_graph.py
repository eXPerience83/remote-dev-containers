import hashlib
import http.client
import io
import json
import unittest
import urllib.error
from unittest.mock import patch, Mock

import ghcr_runtime_graph as graph


def digest(n):
    return f"sha256:{n:064x}"


def index(*children, **fields):
    return {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
            "manifests": [{"digest": child} for child in children], **fields}


def image(**fields):
    return {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {"digest": digest(99)}, "layers": [], **fields}


class GraphTests(unittest.TestCase):
    def test_manifest_references(self):
        doc = index(digest(1), subject={"digest": digest(2)},
                    annotations={"ref": "sha256:" + "a" * 64})
        doc["manifests"][0]["annotations"] = {"vnd.docker.reference.digest": digest(3)}
        children, refs = graph.manifest_refs(doc)
        self.assertEqual(children, {digest(1)})
        self.assertEqual(refs, {digest(1), digest(2), digest(3), "sha256:" + "a" * 64})
        self.assertEqual(graph.manifest_refs(image(subject={"digest": digest(4)})),
                         (set(), {digest(4)}))

    def test_nested_children_deduplicated_and_incoming(self):
        docs = {digest(1): index(digest(2), digest(3)), digest(2): index(digest(3)),
                digest(3): image(subject={"digest": digest(4)}), digest(4): image()}
        inspect = Mock(side_effect=lambda d: graph.manifest_refs(docs[d]))
        result = graph.inspect_graph({digest(1): None, digest(4): None}, {digest(4)}, inspect)
        self.assertEqual(result, {"inspected": 4, "unverified": 0, "unverified_reasons": {},
                                  "complete_observed_graph": True, "incoming": {digest(4): 1}})
        self.assertEqual(inspect.call_count, 4)

    def test_unknown_manifest_blocks_complete_graph(self):
        result = graph.inspect_graph({digest(1): None}, {digest(2)},
                                     Mock(side_effect=ValueError("unknown")))
        self.assertFalse(result["complete_observed_graph"])
        self.assertEqual(result["unverified"], 1)
        self.assertEqual(result["unverified_reasons"], {"invalid manifest or response": 1})

    def test_invalid_schema_or_descriptor(self):
        for doc in ({}, index("invalid"), image(subject={"digest": "invalid"}),
                    image(annotations={"bad": 42}), {**image(), "mediaType": []}):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                graph.manifest_refs(doc)

    def test_exact_bytes_verified(self):
        raw = json.dumps(image()).encode()
        exact = "sha256:" + hashlib.sha256(raw).hexdigest()
        with patch.object(graph, "get", return_value=(200, {}, raw)):
            self.assertEqual(graph.fetch_manifest(exact, "Bearer test"), (set(), set()))
            with self.assertRaises(ValueError):
                graph.fetch_manifest(digest(1), "Bearer test")

    def test_referrers_api_fallback_and_pagination(self):
        empty = json.dumps(index()).encode()
        nonempty = json.dumps(index(digest(3))).encode()
        cases = [([(200, {}, empty)], {}, "api-empty"),
                 ([(200, {"Link": "next"}, empty)], {}, "referrers-pagination-unverified"),
                 ([(200, {}, nonempty)], {}, "referrers-present"),
                 ([(404, {}, b""), (404, {}, b"")], {}, "api-and-fallback-unavailable"),
                 ([(404, {}, b""), (200, {}, empty)], {}, "fallback-empty"),
                 ([(404, {}, b"")], {digest(1).replace(":", "-") + ".sig": digest(2)},
                  "related-tag-present")]
        for replies, tags, expected in cases:
            with self.subTest(expected=expected), patch.object(graph, "get", side_effect=replies) as get:
                self.assertEqual(graph.referrer_state(digest(1), tags, "Bearer test"), expected)
                self.assertEqual(get.call_count, len(replies))

    def test_changed_inventory_and_protected_pin_never_candidate(self):
        records = {digest(1): (1, ("candidate-pr-1",))}
        tags = {"candidate-pr-1": digest(1)}
        historical = {"1": {"reason": "identity-and-manifest-match"}}
        identities = {1: (digest(1), "candidate-pr-1", ())}
        with patch.object(graph, "pull_token", return_value="Bearer test"), \
             patch.object(graph, "fetch_manifest", return_value=(set(), set())), \
             patch.object(graph, "referrer_state", return_value="api-empty"):
            result = graph.runtime_review(records, tags, historical, identities,
                                          lambda: ({}, {}), {digest(1), digest(2)})
        self.assertEqual(result["candidate"], 0)
        self.assertFalse(result["inventory_unchanged"])
        self.assertEqual(result["protected_pins_not_listed"], 1)
        self.assertEqual(result["inspected"], 2)
        self.assertTrue(result["historical_roots"]["1"]["protected_pin"])
        self.assertEqual(result["historical_roots"]["1"]["status"], "HOLD")

    def test_no_matching_roots_avoids_registry_scan(self):
        with patch.object(graph, "pull_token") as token:
            result = graph.runtime_review({}, {}, {"1": {"reason": "identity-mismatch"}},
                                          {1: (digest(1), "tag", ())}, Mock(), set())
        token.assert_not_called()
        self.assertEqual(result["candidate"], 0)

    def test_scan_bound(self):
        with patch.object(graph, "MAX_MANIFESTS", 1):
            with self.assertRaises(ValueError):
                graph.inspect_graph({digest(1): None, digest(2): None}, set(), Mock())


    def test_truncated_chunked_response_normalized(self):
        socket = Mock()
        socket.makefile.return_value = io.BytesIO(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"5\r\nhello\r\n6\r\n wo")
        response = http.client.HTTPResponse(socket)
        response.begin()
        with patch.object(graph.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = [response, TimeoutError()]
            with self.assertRaisesRegex(ValueError, "^registry GET failed$"):
                graph.get(f"{graph.PREFIX}/manifests/{digest(1)}", "Bearer test", graph.ACCEPT)

    def test_retry_transport_error_only_for_registry_reads(self):
        with patch.object(graph.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = [
                TimeoutError(), urllib.error.HTTPError(graph.HOST, 404, "missing", {}, None)]
            self.assertEqual(graph.get(f"{graph.PREFIX}/manifests/{digest(1)}",
                                       "Bearer test", graph.ACCEPT), (404, {}, b""))
            self.assertEqual(opener.return_value.open.call_count, 2)

    def test_specific_http_status_preserved(self):
        with patch.object(graph.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = urllib.error.HTTPError(
                graph.HOST, 404, "missing", {}, None)
            self.assertEqual(graph.get(f"{graph.PREFIX}/manifests/{digest(1)}",
                                       "Bearer test", graph.ACCEPT), (404, {}, b""))
            opener.return_value.open.side_effect = urllib.error.HTTPError(
                graph.HOST, 429, "rate", {}, None)
            with self.assertRaisesRegex(ValueError, "^registry HTTP 429$"):
                graph.get(f"{graph.PREFIX}/manifests/{digest(1)}", "Bearer test", graph.ACCEPT)

    def test_subject_annotations_contribute_incoming_refs(self):
        for factory in (image, index):
            with self.subTest(factory=factory):
                doc = factory(subject={"digest": digest(2), "annotations": {"ref": digest(3)}})
                self.assertEqual(graph.manifest_refs(doc), (set(), {digest(2), digest(3)}))
                result = graph.inspect_graph({digest(1): None}, {digest(3)},
                                             lambda _: graph.manifest_refs(doc))
                self.assertTrue(result["complete_observed_graph"])
                self.assertEqual(result["incoming"], {digest(3): 1})

    def test_invalid_subject_annotations(self):
        for factory in (image, index):
            with self.subTest(factory=factory), self.assertRaisesRegex(ValueError, "invalid annotations"):
                graph.manifest_refs(factory(subject={"digest": digest(2),
                                                    "annotations": {"invalid": 42}}))


if __name__ == "__main__":
    unittest.main()
