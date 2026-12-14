# Workspace and team

Use projects for related work. Use trackers for shots and revisions.
Use Vue Dashboards for project information and resources.
Use Vue Sandboxes for any other page, such as a budget or a schedule.

## Find work and change project status

**Home → Your work** lists assigned shots that need work.
Open a shot to return to its tracker and review context.
The project list provides sorting, filtering, and status grouping.
Users with project-settings access can change status from the project card's status control.
Changing project status does not publish shot versions.

Administrators can use **Search workspace** to find projects, trackers, and files.
Enter at least two characters and select a result.
This global search control is not available to members or share visitors in this release.
Use project navigation and tracker filters for those accounts.

## Add team members

Administrators manage accounts in **Settings → Team**.
A member with **Manage members** access can manage accounts only within their permitted access level.

1. Select **Add member**.
2. Enter a **Username**, **Display name**, and **Password**.
3. Choose **Account type**.
4. For a member, select the required workspace access.
5. Save the account.
6. Give the person their sign-in details through a private channel.

Usernames cannot be changed later. Users can change their password in **Settings → Account**.
Creating an account is not an email invitation or a grant to every project.

## Set project access

Workspace access and project access are separate controls.
An administrator has full workspace access. A member receives the workspace capabilities selected for their account.
These include **Projects**, **Files**, **Manage project content**, **Create projects**, **Delete projects**, and **Manage members**.

The project owner or administrator manages the project's team in project **Settings**.
Add an existing account and choose **Can view** or **Can edit**.
The creator retains owner access. Project access does not override account restrictions or read-only storage.

Members without **Manage project content** have restricted project access.
Assignments determine which shots they can see.
Their project file changes are limited to their own workspace folder.
Assigning a shot can create project membership for the assignee; review access after assigning work.

Use a member account to verify the intended view.
Do not use an administrator account to assess what a restricted user can access.
Share visitors use the separate [share-link rules](SHARING.md).

## Create a Vue Dashboard

1. Open the project.
2. Select **New → Vue Dashboard**.
3. Enter a title.
4. Select **Create Vue Dashboard**.
5. Select **Add block**.
6. Choose a block type and enter its content.

| Block | Use |
| --- | --- |
| **Text** | Write a brief, notes, or project information. |
| **Vue Trackers** | Include selected project trackers. |
| **Resources** | Add links, authorized storage files, or uploaded files. |
| **Client uploads** | Collect files in the configured project target. |

Dashboard edits save automatically. Wait for **Saved**; investigate **Could not save** before leaving the page.
Dashboard edits require project edit access.
Check a shared dashboard as a visitor; team access does not prove share access.
For incoming files, confirm the block's target and upload permissions with a small sample.

## Build a Vue Sandbox

A Vue Sandbox is a web page for one project, such as a budget, a schedule or a
client overview. You decide what it shows and how it looks.

1. Open the project.
2. Select **New → Vue Sandbox**.
3. Enter a name, then select **Create**.
4. Choose how to start:
   - **Ask your AI agent**: copy the prompt, add what the page must show, and
     give it to your connected agent. The agent saves the page in the sandbox.
   - **Paste code**: paste HTML, or press Ctrl+V (⌘V on a Mac) anywhere on the
     blank page.
   - **Upload a file**: choose an HTML file, or drop it on the page.
5. Check the page, then select **Save version**.

Select **Edit code** to change the page yourself. The page beside the code
updates while you type. Select **Code**, **Split** or **Page** to change the
layout. Press Ctrl+S (⌘S) to save. Describe your change in the box next to
**Save version** so the team can find it in the history later.

Every save adds a version. Select **History** to see all versions, who saved
each one, and which agent saved it. Select a version to see that page. Select
**Compare with current** to see the lines that changed. Select **Restore this
version** to make it the page again: Vue.io saves a copy of it as the newest
version, so no version is deleted.

An open sandbox shows a new version by itself, for example after an agent
saves a change. If someone saves while you edit, Vue.io asks before your save
replaces their version. Unsaved changes stay when you open another part of the
project; they come back when you open the sandbox again.

A sandbox page is one HTML file of up to 5 MB, with its CSS and JavaScript
inside. It can load libraries, fonts and images from other websites. The page
runs in an isolated frame: it cannot read Vue.io data, use Vue.io as the
viewer, or keep storage between visits. Put every value that the page shows in
the page itself.

People with project edit access can build, change, restore and delete
sandboxes. Other project members who manage project content can view them and
their history. Restricted members do not see sandboxes.

## Work with project files

Use **New → Folder** to create a folder in the current project location.
Use **New → Upload Files** to copy files from your browser's computer.
Use **New → Link from storage** to reference available files on authorized host storage.
A link depends on the original storage remaining connected.

A single click selects a sidebar file. Double-click opens it.
Open folders refresh when visible files change.
Large folders, network storage, or files still being written can take longer to update.
See [Automatic folder updates](SELF_HOSTING.md#automatic-folder-updates).

To open a file in other software without a download, select **Copy path**.
It is on each tracker card, in the version list, on each extra, in the **File info** tab and in the File Browser menu of a file.
Paste the path into the Import dialog. On a Mac, press ⌘⇧G in the dialog first.
**Copy path** shows after an administrator enters a network path in
[Settings → Storage](STORAGE_OPERATIONS.md#let-people-copy-file-paths).

File deletion is not the same as removing a version from a tracker.
Read the confirmation for the selected operation before deleting content.
For moved project folders, use [Change a project folder](STORAGE_OPERATIONS.md#change-a-project-folder).

## Read notifications

The notification tray shows activity that your account can access.
Open a notification to return to the related content.
Use **Settings → Notifications** to select activity categories and delivery channels.
Categories include comments, status, assignments, versions, downloads, and general updates.

Discord delivery needs an administrator-configured bot and channel mapping.
Selecting Discord in personal preferences does not create that connection.
To configure it, an administrator opens **Settings → Notifications**:

1. Enter the bot's **Application ID**, **Public base URL**, and **Bot token**.
2. Save the provider settings.
3. Use **Open invite** to add the bot to the intended Discord server.
4. Give the bot access to the intended channel in Discord.
5. Use **Connect Discord channel**.
6. Select the Vue.io **Recipient**, channel ID, scope, and activity filters.
7. Save the mapping.
8. Select **Test**, then inspect **Delivery history**.

Vue.io evaluates activity using the selected recipient's visibility and preferences.
Discord messages leave your host. Use a channel whose members may receive that project information.
Keep the bot token private. Leave **Mention @everyone** off unless that notification is intentional.

## Connect an agent

An agent, such as Claude Code, Codex or OpenClaw, connects to Vue.io through
its MCP server. The agent uses a key bound to a Vue.io user. It can do what
that user can do in Vue.io, and nothing more.

1. Open **Settings → Agent keys**.
2. Select **New key**, or **New personal key** for an administrator's own key.
3. Select **Copy MCP setup**.
4. Run the command for your agent from the copied text, or add the server to
   the agent's MCP configuration.

The agent finds every Vue.io feature through the MCP server. When Vue.io gets
a new feature, connected agents can use it at once. There is no setup to
update.

An agent can create and change Vue Sandboxes with the `sandbox_create`,
`sandbox_get` and `sandbox_save` tools. For a small change, such as one
invoice status, the agent sends only the text to replace. Each save adds a
version that names the agent.

### Review work from an agent

Ask the agent to send a private review. Sign in with the Vue.io account
that the agent uses. Open the link in chat or select **Reviews** in Vue.io.
Only that account and its connected agents can open the review.

- Each link opens the files from one round. **All latest** shows the newest
  version of each file, including files left unchanged in later rounds.
- Open a file to add timed notes, drawings or voice notes. Use the version
  menu to compare revisions. Select the note count on a file to read its
  notes even when the source is offline.
- A review can stand alone. You can add or change a project label at any
  time. The label gives no one access. Reviews do not create trackers or
  add comments to a file or a client share.
- Reviews move to **Archived** after 30 days without activity. Links and
  notes stay available. Select **Restore**, add a note or submit another
  round to return a review to **Active**.

Vue.io reads the original files in place. Keep a separate source file for
each revision. If a source is deleted or replaced, an older version can go
offline. **Download all** uses the server's ZIP limits. You can also
download files individually.

For MCP, use `review_create` with a title and up to 10,000 entries in
`files`. Each entry needs a relative File Browser `path` or an existing
`media_asset_id`. A local file on the agent's machine must first be
accessible to Vue.io. Set `project_id` only when the task clearly identifies
a project. Send the returned round URL on a line by itself.

Use `reviews_list` to find earlier reviews and `review_get` to get item IDs.
Read notes with `review_feedback` and inspect marked frames with
`review_frame`. Follow `next_offset` for more results. Use `review_submit`
with the same review ID and the original `item_id` for each revised file.
Omit `item_id` for a new file. Use `review_archive` to put a review away.

### Connect a chat app

Chat apps such as Claude and ChatGPT connect without a key. They use Sign in
with Vue.io.

1. In the chat app, add a custom connector with the address
   `https://<your Vue.io address>/api/mcp`.
2. Sign in to Vue.io in the window that opens, then select **Allow**.

The app acts as you, with your permissions. Chat apps connect from the
internet, so Vue.io must have a public https address. To disconnect an app,
open **Settings → Agent keys** and select **Disconnect** under
**Connected apps**.

**New managed key** in this UI creates a key for the current administrator.
For a restricted agent, create a personal key while signed in as the intended member.
The full key is shown once. **Reissue** replaces its value; update the agent after reissuing.
**Copy MCP setup** on an existing key also replaces the key. It is not a read-only copy action.
Revoke keys that are no longer needed.

Agents remain subject to account access, project roles, assignments, and content visibility.
Vue.io records changes that an agent makes with the key name in the history.
Agents cannot manage agent keys, passwords or the Discord bot token, or create accounts.
Host storage registration and browser-only administration do not become available through an agent key.
Do not put a key in a URL, shared document, or public issue.

## Change workspace appearance

Administrators set the team name and logo in **Settings → Team**.
Trackers can override the greeting and logo for their delivery page.
Administrators change workspace colors in **Settings → Theme**.
Check text contrast in the preview before saving changes.
These controls change presentation, not project permissions or storage.
