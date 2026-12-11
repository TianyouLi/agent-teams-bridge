# Setting up Teams: the channel and the notification workflow

This is the one-time setup in Microsoft Teams. You need it once for all your machines.

- **The channel** is where the sessions post: a new post each time a session becomes away, and
  replies to it while it stays away. Required.
- **The Workflows webhook** is optional, but recommended. The bridge reads the channel and posts
  replies through Microsoft Graph, as you. Teams does not notify you of your own posts, so
  without the webhook your phone stays silent. Posts that come through a Workflows webhook are
  made by the Workflows app, so they notify you like anyone else's message. The bridge posts
  through the webhook when one is configured, and falls back to Graph if the webhook fails.

When you are done, run `teams-bridge setup`: it asks for the team, the channel and the webhook
link (see the [README](../README.md#quick-start)).

## Before you start: a team where you can add a private channel

Channels live in a team, and many organizations do not let everyone create teams. You need a
team where you can add a **private** channel: you are an owner of the team, or its owners let
members create private channels (and your organization allows private channels at all). Quick
check: the team's **…** menu shows **Add channel**, and **Private** can be chosen as its type.

If you cannot create a team:

- **Use a team you already own**, any team, also a large one, and add a private channel with only
  you in it. The other members, and the other owners, may see that the channel exists and its
  name, but not its posts: pick a name that tells nothing.
- **Or ask an owner** of a team to create a private channel and add you to it (as owner or
  member).

Either way the Workflows webhook posts there and notifies you, and the bridge reads your replies
through Graph, as for a channel of your own team.

## 1. Create a private channel

1. In the Teams sidebar, click **…** (More options) next to the team, then **Add channel**.

   ![Add channel](teams-workflow/1-add-channel.png)

2. Set it up as follows, then click **Create**.

   | Setting | Value | Why |
   |---|---|---|
   | Channel name | e.g. `claude-sessions` | |
   | Channel type | **Private** | only you (and whom you invite) see what your sessions post |
   | Layout | **Threads** | each session's posts and your replies stay together in one thread |

   ![Create a channel](teams-workflow/2-create-channel.png)

Only your own messages in the channel reach your sessions; other members cannot steer them.

## 2. Create the workflow

The bridge needs no state from the workflow. Every post it sends carries the session's key
and hour (`cc-`, the start of the session id, and the day and hour of the post it belongs to,
e.g. `cc-0e025f15-1207-15`) in a `thread` field, and also in the text of the card. The workflow
finds the post by it and replies to it. When the field is empty, or there is no such post yet,
the card starts a new post: the bridge sends an empty `thread` when a session becomes away (at
most once an hour), so that your phone notifies you.

### Quickest: import it

[`teams-workflow/workflow.zip`](teams-workflow/workflow.zip) is the flow below, ready to import.

1. Download it, open [Power Automate](https://make.powerautomate.com) and click **My flows**,
   **Import**, **Import Package (Legacy)**. Upload the file. (The Workflows app in Teams can't
   import; flows imported here show up there too.)
2. Under **Related resources**, click **Select during import** next to **Microsoft Teams**, pick
   your Teams connection (or create one: Teams asks you to sign in), then click **Import**.
3. Open the imported flow **agent-teams-bridge** and click **Edit**. In each of its four Teams
   actions (the two **Post card in a chat or channel**, **Get messages**, **Reply with an
   adaptive card in a channel**) set **Team** and **Channel** to the channel of step 1. The
   package names no channel, so it can't post anywhere until you do.
4. Save, and copy the webhook link: in the flow's trigger, **When a Teams webhook request is
   received**, or from Teams as in steps 4 and 5 below. The link is new, made for your flow when
   you import it.

The package is made with `python3 tools/workflow_package.py <your export.zip>`, which replaces
everything in an export that names its author, tenant, team, channel or connection.

### Or build it yourself

1. In the Teams sidebar, click **…**, then **Workflows**.

   ![The Workflows app](teams-workflow/3-workflows-app.png)

2. Click **+ Build from scratch**.

   ![Build from scratch](teams-workflow/4-build-from-scratch.png)

3. Build this flow. Every Teams action posts as **Flow bot** to the team and channel of step 1.

   ![The workflow](teams-workflow/5-workflow.png)

   | Step | Action | Settings |
   |---|---|---|
   | Trigger | **When a Teams webhook request is received** | Who can trigger the flow: **Anyone**. The bridge sends no Microsoft login with its posts; the secret in the link protects it. In the trigger's settings, set concurrency control on, with degree of parallelism 1, so that two posts arriving at once don't both start a thread. |
   | Condition | **Condition** | `empty(triggerBody()?['thread'])` is equal to `true` |
   | … True | **Post card in a chat or channel** | Adaptive card: `first(triggerBody()?['attachments'])?['content']` |
   | … False | **Get messages** | the channel |
   | | **Filter array** | From: the messages of **Get messages**; keep the items where `contains(string(item()), triggerBody()?['thread'])` is equal to `true` |
   | | **Condition 2** | `length(body('Filter_array'))` is equal to `0` |
   | … True | **Post card in a chat or channel** | as above: no thread yet, so this post starts it |
   | … False | **Reply with an adaptive card in a channel** | Message: `first(body('Filter_array'))?['id']`; Adaptive card: as above |

   Both "new post" branches matter: an empty `thread` starts the post of a new hour, and
   a key that is not found yet (e.g. a post still on its way) starts one too.

4. Save. Then open the workflow from **Your workflows**.

   ![Your workflows](teams-workflow/6-your-workflows.png)

5. On its details page, click **Copy webhook link**.

   ![Copy webhook link](teams-workflow/7-copy-webhook-link.png)

Treat the link like a password: whoever has it can post to the channel. `teams-bridge setup`
keeps it in `~/.config/agent-teams-bridge/config.json`, readable by you only. It never goes into
the repository or onto a command line.

**Simpler alternative:** the ready-made template **Send webhook alerts to a channel** also works.
It posts every card as a new post instead of replying in the session's thread. The bridge still
finds your replies, because it looks at every post carrying the session's key. You just get more
posts in the channel.

## 3. Connect the bridge

```sh
teams-bridge setup     # team, channel, and paste the webhook link
teams-bridge test      # posts a test message through the webhook and waits for your reply
```

On another machine, copy `config.json` and run `teams-bridge login` and `teams-bridge install`
there (see [Several machines](usage.md#in-the-channel-and-at-the-terminal)). The same channel and workflow serve every
machine.

## What the bridge sends

One POST per post, as the workflow expects:

```json
{
  "type": "message",
  "thread": "cc-0e025f15-1207-15]",
  "attachments": [{
    "contentType": "application/vnd.microsoft.card.adaptive",
    "content": {
      "type": "AdaptiveCard", "version": "1.4",
      "body": [
        {"type": "TextBlock", "text": "[claude myhost · myproject · cc-0e025f15-1207-15]", "wrap": true},
        {"type": "TextBlock", "text": "**🤖 Claude finished its turn**", "wrap": true},
        {"type": "TextBlock", "text": "Tests pass. Shall I open the PR?", "wrap": true},
        {"type": "TextBlock", "text": "— reply here to answer · /mute: this session stops posting here", "wrap": true}
      ],
      "fallbackText": "..."
    }
  }]
}
```

The first line of the card names the post. Its end, the key and hour with the closing bracket,
is what the workflow's filter looks for (`thread`), so that a key quoted further down in another
post does not match; the bridge itself reads the session's key, `cc-0e025f15`, from the first
line of every post. Use plain ASCII for the key: inside the card's JSON,
characters such as "·" are escaped, so a filter on them would not match.
