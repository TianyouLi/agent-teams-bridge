"""docs/teams-workflow/workflow.zip: importable, and naming no one."""
import json
import os
import sys
import unittest

from support import REPO

sys.path.insert(0, os.path.join(REPO, "tools"))
import workflow_package  # noqa: E402

PACKAGE = os.path.join(REPO, "docs", "teams-workflow", "workflow.zip")


class Package(unittest.TestCase):
    def setUp(self):
        self.files = workflow_package.read(PACKAGE)

    def test_names_no_one(self):
        self.assertEqual(workflow_package.leaks(self.files), [])

    def test_leaks_are_found(self):
        dirty = {"definition.json": json.dumps({
            "tenantId": "46c98d88-e344-4ed4-8496-4ed7712e255d", "displayName": "someone@example.com",
            "channelId": "19:abc@thread.skype", "connectionName": "shared-teams-" + "a" * 32}).encode()}
        self.assertEqual(len(workflow_package.leaks(dirty)), 4)
        self.assertEqual(workflow_package.leaks(workflow_package.sanitize(dirty)), [])

    def test_sanitizing_again_changes_nothing(self):
        self.assertEqual(workflow_package.sanitize(self.files), self.files)

    def test_imports_as_a_new_flow(self):
        manifest = json.loads(self.files["manifest.json"])
        flows = [r for r in manifest["resources"].values() if r["type"] == "Microsoft.Flow/flows"]
        self.assertEqual([f["suggestedCreationType"] for f in flows], ["New"])
        assets = json.loads(self.files["Microsoft.Flow/flows/manifest.json"])["flowAssets"]["assetPaths"]
        for a in assets:
            self.assertIn("Microsoft.Flow/flows/%s/definition.json" % a, self.files)

    def test_the_flow_is_the_documented_one(self):
        name = [n for n in self.files if n.endswith("/definition.json")][0]
        flow = json.loads(self.files[name])["properties"]["definition"]
        trigger = flow["triggers"]["manual"]
        self.assertEqual(trigger["kind"], "TeamsWebhook")
        self.assertEqual(trigger["inputs"]["triggerAuthenticationType"], "All")
        self.assertEqual(trigger["runtimeConfiguration"]["concurrency"]["runs"], 1)
        s = json.dumps(flow)
        for expr in ("@empty(triggerBody()?['thread'])", "@contains(string(item()), triggerBody()?['thread'])",
                     "@length(body('Filter_array'))", "@first(body('Filter_array'))?['id']"):
            self.assertIn(expr, s)
        for op in ("PostCardToConversation", "GetMessagesFromChannel", "ReplyWithCardToConversation"):
            self.assertIn(op, s)


if __name__ == "__main__":
    unittest.main()
