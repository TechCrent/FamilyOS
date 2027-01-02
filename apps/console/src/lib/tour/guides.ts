/**
 * The console's guides: how to do each thing, button by button, on the real pages. Parts are named by the words on
 * them (see ./find.ts). `press` steps really open the next page or form. Nothing here presses anything that
 * saves, sends, removes or shuts down: the last button is shown, and the person presses it.
 */
import type { Guide, TourStep } from "./engine";

const C = "/command-centre";
const tap = (label: string, text = `Click ${label}.`, none?: string): TourStep => ({ target: `tap:${label}`, text, press: true, none });
const field = (label: string, text: string): TourStep => ({ target: `field:${label}`, text });
const see = (target: string, text: string): TourStep => ({ target, text });
const end = (label: string, text = `Then click ${label}. That's it.`): TourStep => ({ target: `tap:${label}`, text });
const row = (text: string, none: string): TourStep => ({ target: "row", text, press: true, none });
/** Where the page is in the menu, then the page itself. */
const at = (path: string, name: string, first: TourStep): TourStep[] => [
  { target: `[data-tour="nav:${C}${path}"], .phone-bar .phone-menu`, text: `Open ${name} from the menu.`, wait: 400 },
  { ...first, route: `${C}${path}`, wait: 5000 },
];
const MORE = "More actions";

export const GUIDES: Record<string, Guide[]> = {
  [C]: [
    { id: "needs", title: "See what needs you today", words: "home waiting decisions overdue", steps: at("", "Home", tap("Needs you", "Everything waiting for you is under Needs you.")).concat(
      see("tap:This week", "What's coming up is here."), see("tap:Recent activity", "And what others have done."), see("tap:Boards", "Boards hold the figures you choose.")) },
  ],
  [`${C}/approvals`]: [
    { id: "decide", title: "Approve or reject a request", words: "decision", steps: [
      ...at("/approvals", "Approvals", tap("Waiting for you")),
      row("Click a request to read it.", "Nothing is waiting for you now. New requests show here."),
      see("tap:Approve", "Approve it here, or use the buttons beside it."),
    ] },
    { id: "all", title: "See everyone's requests", words: "family pending", steps: [...at("/approvals", "Approvals", tap("Everyone's requests")), see("main", "Every request, and where it has got to.")] },
  ],
  [`${C}/tasks`]: [
    { id: "new", title: "Give someone a task", words: "create assign job", steps: [
      ...at("/tasks", "Tasks", tap("New task")),
      field("Title", "Write what needs doing."), field("For", "Choose who does it. They're told straight away."),
      field("Priority", "Say how important it is."), field("Due", "Choose the day it's due."), end("Create task"),
    ] },
    { id: "home", title: "Add a household task", words: "house chore home", steps: [
      ...at("/tasks", "Tasks", tap("New task")), see(".ui-dialog-panel", "Under Whose in the family, choose the home, then say what needs doing."),
    ] },
    { id: "change", title: "Change, hold or cancel a task", words: "edit repeat hand over", steps: [
      ...at("/tasks", "Tasks", row("Click the task.", "There are no tasks yet.")), see(`tap:${MORE}`, "Edit, repeat, hand over and cancel are in here."), see("tap:Comments", "Talk about it here."),
    ] },
    { id: "project", title: "Start a project", words: "group of tasks", steps: [...at("/tasks", "Tasks", tap("Projects")), tap("New project"), field("Name", "Name the project."), end("Start project")] },
  ],
  [`${C}/calendar`]: [
    { id: "event", title: "Add an event", words: "meeting birthday date invite", steps: [
      ...at("/calendar", "Calendar", tap("New event")), field("Title", "Name the event."), field("Calendar", "Choose whose calendar it goes on."),
      field("Date", "Choose the day."), field("Starts", "And when it starts and ends."), end("Add event"),
    ] },
    { id: "free", title: "Find a time everyone is free", words: "available schedule", steps: [...at("/calendar", "Calendar", tap("Find a time")), field("People", "Choose who must be there.")] },
  ],
  [`${C}/messages`]: [
    { id: "message", title: "Message someone", words: "chat write", steps: [...at("/messages", "Messages", tap("Message someone")), field("Person", "Choose who."), end("Start conversation")] },
    { id: "group", title: "Start a group", words: "chat several", steps: [...at("/messages", "Messages", tap("New group")), field("Name", "Name the group."), field("People", "Choose who is in it."), end("Create group")] },
  ],
  [`${C}/ask`]: [
    { id: "ask", title: "Ask FamilyAI a question", words: "assistant", steps: [{ route: `${C}/ask`, target: "main textarea", text: "Type your question here, then press Enter.", wait: 5000 }, see("main .page-title", "Ask about people, tasks, money or dates.")] },
    { id: "do", title: "Have FamilyAI do something", words: "assistant task event share remind action confirm", steps: [{ route: `${C}/ask`, target: "main textarea", text: "Ask for it, like “Add a task to buy cement”.", wait: 5000 }, see("main .page-title", "Check the card it shows. Nothing happens until you click Confirm."), see("tap:Activity", "Everything it has done is here.")] },
    { id: "remember", title: "Choose what FamilyAI remembers", words: "assistant memory", steps: [{ ...tap("Memory"), route: `${C}/ask`, wait: 5000 }, field("Remember things I tell you", "Turn this on, then tell it how you like things done.")] },
    { id: "briefing", title: "Get a daily briefing or reminders", words: "assistant morning remind", steps: [{ ...tap("Briefing"), route: `${C}/ask`, wait: 5000 }, field("Send me a daily briefing", "Turn it on and choose the time."), field("Let me ask for reminders", "Turn this on, then say “Remind me on Friday”.")] },
  ],
  [`${C}/members`]: [
    { id: "add", title: "Add someone to the family", words: "person member baby child relative tree", steps: [
      ...at("/members", "Family", tap("Add a person")), field("Legal name", "Write their full name."), field("Date of birth", "Add their birthday, if you know it."),
      field("Gender", "Choose this, so son, sister and the rest read right."), field("Related to", "Choose someone they're related to. Then say how."), end("Add person"),
    ] },
    { id: "relate", title: "Say how two people are related", words: "relationship half sibling partner husband wife adopted step", steps: [
      ...at("/members", "Family", row("Click one of the two people.", "Add someone first.")), tap("Relationships"), tap("Record", "Click Record."),
      field("Who", "Choose the other person. Then say how they're related."), end("Record"),
    ] },
    { id: "tree", title: "Look at the family tree", words: "generations print", steps: [...at("/members", "Family", tap("Tree")), see("tap:Fit", "Fit everyone on the screen."), see("tap:Zoom in", "Zoom in here. Click a person to see them.")] },
    { id: "check", title: "Check new people and changes", words: "verify correction duplicate review", steps: [...at("/members", "Family", tap("Review")), see("main", "Read each one, then accept or reject it.")] },
    { id: "event", title: "Record a life event", words: "graduation wedding death timeline", steps: [...at("/members", "Family", tap("Timeline")), tap("Record an event"), field("Kind of event", "Choose what happened."), field("Who", "Choose who it's about."), end("Record event")] },
  ],
  [`${C}/relationships`]: [
    { id: "friend", title: "Record a family friend or institution", words: "neighbour church school outside", steps: [...at("/relationships", "Relationships", tap("Record a relationship")), field("Name", "Name them."), end("Record")] },
    { id: "trust", title: "Hand over a responsibility", words: "delegate entrust", steps: [...at("/relationships", "Relationships", tap("Responsibilities")), see("main", "What each person is trusted with, and until when.")] },
  ],
  [`${C}/contacts`]: [
    { id: "add", title: "Add a contact", words: "phone number doctor lawyer", steps: [...at("/contacts", "Contacts", tap("Add a contact")), field("Name", "Write their name."), field("Category", "Choose what they are, such as doctor."), field("Phone", "Add their number."), end("Add contact")] },
    { id: "share", title: "Share or change a contact", words: "edit outdated emergency", steps: [...at("/contacts", "Contacts", row("Click the contact.", "There are no contacts yet.")), see(`tap:${MORE}`, "Edit, share and mark as emergency are in here.")] },
  ],
  [`${C}/property`]: [
    { id: "add", title: "Register a property", words: "house land plot", steps: [...at("/property", "Property", tap("Register a property")), end("Next", "Read the i, then click Next. A form follows.")] },
    { id: "repair", title: "Report a repair or record rent", words: "maintenance tenant upkeep", steps: [...at("/property", "Property", row("Click the property.", "There are no properties yet.")), tap("Upkeep", "Repairs are under Upkeep."), see("tap:Occupancy", "Tenants and rent are under Occupancy.")] },
    { id: "building", title: "Follow building work", words: "construction contractor stage budget cost limit", steps: [...at("/property", "Property", row("Click the property.", "There are no properties yet.")), tap("Upkeep", "Building work is under Upkeep."), see("main", "Add a project with a limit, then its stages, costs and papers.")] },
    { id: "send", title: "Send money to be recorded", words: "record money in out book family keeper", steps: [...at("/property", "Property", row("Click the property.", "There are no properties yet.")), tap("Money", "Its money is under Money."), see("main", "If you can't record here, use Send to be recorded. You can take it back.")] },
  ],
  [`${C}/business`]: [
    { id: "add", title: "Register a business", words: "company", steps: [...at("/business", "Business", tap("Register a business")), end("Next", "Read the i, then click Next. A form follows.")] },
    { id: "open", title: "Add people to a business", words: "staff owner shares", steps: [...at("/business", "Business", row("Click the business.", "There are no businesses yet.")), see('main [role="tablist"]:last-of-type', "Its people, ownership and contracts are in these tabs.")] },
    { id: "send", title: "Send money to be recorded", words: "record money in out book family keeper", steps: [...at("/business", "Business", row("Click the business.", "There are no businesses yet.")), tap("Money", "Its money is under Money."), see("main", "If you can't record here, use Send to be recorded. You can take it back.")] },
  ],
  [`${C}/deals`]: [
    { id: "add", title: "Start a family deal", words: "partners land buy sell one-off", steps: [...at("/deals", "Deals", tap("Start a deal")), end("Next", "Read the i, then click Next. A form follows.")] },
    { id: "money", title: "Add money to a deal", words: "put in cost money back", steps: [...at("/deals", "Deals", row("Click the deal.", "There are no deals yet.")), see("tap:Add money", "Record money put in, a cost, or money back here.")] },
  ],
  [`${C}/finance`]: [
    { id: "fund", title: "Set up a fund", words: "workspace money new account", steps: [...at("/finance", "Finance", tap("New workspace")), field("Name", "Name the fund."), field("Kind", "Choose what it's for."), field("Currency", "Choose the money it uses."), end("Create workspace")] },
    { id: "pay", title: "Pay someone from a fund", words: "payment send money request", steps: [...at("/finance", "Finance", tap("Workspaces")), row("Click the fund.", "Set up a fund first."), tap("Paying out"), tap("Payments"), tap("Prepare a payment", "Click Prepare a payment.", "Add an account to this fund first."), see(".ui-dialog-panel", "Fill this in. Someone else approves it before money moves.")] },
    { id: "in", title: "Record money in or out", words: "transaction income expense", steps: [...at("/finance", "Finance", tap("Workspaces")), row("Click the fund.", "Set up a fund first."), tap("Transactions"), see("tap:Record", "Fill in the line. A charge may show for money out: change or remove it.")] },
    { id: "banks", title: "Set what a bank or network charges", words: "charge fee mobile money", steps: [...at("/finance", "Finance", tap("Banks and mobile money")), see("main", "Each bank and network, and what it charges."), see("tap:Add one", "Add a bank or network and its charges.")] },
    { id: "waiting", title: "Answer money sent to be recorded", words: "confirm record decline waiting sent", steps: [...at("/finance", "Finance", see("main", "Money sent to be recorded shows under Waiting for you, when there is some.")), see("main", "Click Confirm and choose the account and category, or Don't record it.")] },
    { id: "dues", title: "Set up monthly dues", words: "contribution plan collect", steps: [...at("/finance", "Finance", tap("Workspaces")), row("Click the fund.", "Set up a fund first."), tap("Contributions"), tap("Plans"), tap("New plan"), field("Plan name", "Name it, such as Monthly dues."), see(".ui-dialog-panel", "Choose the amount, how often, and who pays.")] },
    { id: "access", title: "Let someone see or manage a fund", words: "permission keeper viewer", steps: [...at("/finance", "Finance", tap("Permissions")), tap("Give access", "Click Give access beside the fund."), field("Who", "Choose the person."), field("What they can do", "Choose what they may do."), end("Give access")] },
    { id: "keeper", title: "Change who keeps an account", words: "keeper treasurer hold money", steps: [...at("/finance", "Finance", tap("Permissions")), tap("Keepers", "Click Keepers beside the fund."), field("Account", "Choose the account."), field("New keeper", "Choose the person who holds the money."), end("Change keeper")] },
    { id: "child", title: "Choose who looks after a child's money", words: "guardian minor under 18 investment", steps: [...at("/finance", "Finance", tap("Permissions")), tap("Children"), tap("Add someone", "Click Add someone beside the child."), see(".ui-dialog-panel", "Choose any adult: a parent, sibling or other relative.")] },
    { id: "invest", title: "See and export investments", words: "shares treasury bills crypto", steps: [...at("/finance", "Finance", tap("Investments")), see("main", "Every investment you may see, and what it's worth."), see("tap:Export the register (CSV)", "Download the list here.")] },
  ],
  [`${C}/documents`]: [
    { id: "add", title: "Upload a document", words: "file scan paper", steps: [...at("/documents", "Documents", tap("Add a document")), see("field:Choose a file*|.ui-dialog-panel", "Choose the file, or drop it here."), field("Title", "Name it."), field("Owned by", "Say whose it is."), end("Upload")] },
    { id: "open", title: "Download a document or see who can", words: "share access version", steps: [...at("/documents", "Documents", row("Click the document.", "There are no documents yet.")), see("tap:Download", "Download it here."), see("tap:Who can see it", "Change who can see it here.")] },
  ],
  [`${C}/directory`]: [
    { id: "add", title: "Add an app or service", words: "provider subscription", steps: [...at("/directory", "Services", tap("List an application")), see(".ui-dialog-panel", "Say what it is and what it's for.")] },
  ],
  [`${C}/households`]: [
    { id: "add", title: "Add a home", words: "household house", steps: [...at("/households", "Households", tap("Register a household")), field("Household name", "Name the home."), field("Kind", "Choose the kind."), end("Register household")] },
    { id: "who", title: "Add someone to a home", words: "occupant lives", steps: [...at("/households", "Households", row("Click the home.", "Add a home first.")), tap("Add an occupant"), see(".ui-dialog-panel", "Choose the person, and when they moved in.")] },
  ],
  [`${C}/welfare`]: [
    { id: "case", title: "Follow someone who needs help", words: "case care support emergency", steps: [...at("/welfare", "Welfare", tap("Cases")), row("Click the case.", "No one needs help right now."), see("tap:Overview", "What's agreed, and what to do next."), see("tap:Emergencies", "Emergencies are kept here.")] },
  ],
  [`${C}/education`]: [
    { id: "school", title: "See someone's schooling", words: "school results", steps: [...at("/education", "Education", row("Click the person.", "No schooling is recorded yet.")), see("main", "Their schools and results show here.")] },
  ],
  [`${C}/governance`]: [
    { id: "propose", title: "Bring something to a vote", words: "proposal decision council", steps: [...at("/governance", "Governance", tap("Decisions")), tap("Bring a proposal"), field("Deciding body", "Choose who decides."), field("Title", "Name it."), field("What exactly should be decided", "Write exactly what people are voting on."), end("Draft proposal")] },
    { id: "meeting", title: "Schedule a family meeting", words: "council agenda", steps: [...at("/governance", "Governance", tap("Meetings")), tap("Schedule a meeting"), see(".ui-dialog-panel", "Choose who meets, and when.")] },
    { id: "office", title: "Appoint someone to an office", words: "chairperson secretary officer", steps: [...at("/governance", "Governance", tap("Offices")), row("Click the office.", "Click New office to make one first."), tap("Appoint"), see(".ui-dialog-panel", "Choose the person, and when they start.")] },
  ],
  [`${C}/security`]: [
    { id: "device", title: "Approve or block a phone", words: "device lost stolen revoke waiting", steps: [...at("/security", "Security", tap("Devices")), field("Waiting for approval only", "Tick this to see new phones."), see("tap:Revoke", "Block a lost phone here.")] },
    { id: "session", title: "Sign someone out", words: "session end", steps: [...at("/security", "Security", tap("Sessions")), see("main", "Everyone signed in now. End any of them here.")] },
    { id: "alerts", title: "Check strange sign-ins", words: "alert password attack", steps: [...at("/security", "Security", tap("Sign-in alerts")), see("main", "Failed and unusual sign-ins show here.")] },
  ],
  [`${C}/roles`]: [
    { id: "new", title: "Make a role", words: "powers permission", steps: [...at("/roles", "Roles", tap("New role")), field("Name", "Name the role."), field("First power", "Choose what it allows. Add more after."), field("Your password", "Confirm it's you."), end("Create role")] },
    { id: "give", title: "Give someone a role", words: "assign officer take away", steps: [...at("/roles", "Roles", row("Click the role.", "Make a role first.")), tap("Give to a member"), field("Family member", "Choose the person."), end("Give role")] },
  ],
  [`${C}/private-access`]: [
    { id: "ask", title: "Ask to see something private", words: "consent emergency", steps: [...at("/private-access", "Private access", tap("Ask for access")), field("Member", "Choose whose it is."), field("Private area", "Choose what you need to see."), field("What do you need, and why", "Say why. They read this."), end("Send request")] },
  ],
  [`${C}/activity`]: [
    { id: "log", title: "See who did what", words: "audit history log", steps: [...at("/activity", "Activity", tap("Feed")), see("main", "The latest, newest first."), see("tap:Log", "The full record is under Log.")] },
  ],
  [`${C}/analytics`]: [
    { id: "charts", title: "See charts and reports", words: "figures statistics", steps: at("/analytics", "Analytics", see("main", "Charts and reports about the family.")) },
  ],
  [`${C}/operations`]: [
    { id: "check", title: "Check everything is running", words: "health server cost", steps: [...at("/operations", "Operations", tap("Overview")), see("tap:Run checks now", "Check again now.")] },
    { id: "apps", title: "Send out an app update", words: "phone version publish upload apk", steps: [
      ...at("/operations", "Operations", tap("Phone apps")),
      tap("Upload the 64-bit file of FamilyOS", "Click Upload 64-bit beside the app, then do the same for the 32-bit file."),
      field("App file", "Choose the new app file."), field("What's new (optional)", "Say what changed. People see it before they update."),
      end("Upload", "Then click Upload. Once both files are up, everyone who uses the app is told."),
    ] },
    { id: "shutdown", title: "Shut everything down in an emergency", words: "stop pause turn off kill", steps: [
      ...at("/operations", "Operations", tap("Shut down", "The emergency shutdown is at the bottom. Click it.")),
      field("Why", "Say why."), field("Authenticator code", "Enter your password and code."), see("field:Type SHUT DOWN", "Type the words exactly."),
      see(".shutdown-tick", "Tick this to sign everyone out too."), see(".ui-dialog-panel [type=submit]", "This stops everything. Turn it back on from the same screen."),
    ] },
  ],
  [`${C}/console`]: [
    { id: "account", title: "Give someone an account", words: "username sign in new member", steps: [
      ...at("/console", "Console", tap("New account")), field("Already on the family tree", "Choose them, if they're already in the family."), field("Username", "Choose their username."),
      field("Email (optional)", "Their sign-in details go here."), end("Create account"),
    ] },
    { id: "successor", title: "Choose who takes over the console", words: "successor holder", steps: [...at("/console", "Console", tap("Successors")), see("main", "Name who takes over if you can't.")] },
  ],
  [`${C}/assistant`]: [
    { id: "who", title: "Choose who may use FamilyAI", words: "allow limit people", steps: [...at("/assistant", "Assistant", tap("People")), see("main", "Set each person's share, or stop their use.")] },
    { id: "limit", title: "Set a monthly spending limit", words: "cost budget turn off", steps: [...at("/assistant", "Assistant", tap("Settings")), field("Let family members use the assistant", "Turn it on or off for everyone."), field("Limit in US dollars", "Set the most it may cost."), end("Save")] },
  ],
};

const CIRCLE = `${C}/circle`;
const circle = (path: string, first: TourStep): TourStep[] => [
  { target: '.mode-switch a[href$="/circle"], .phone-bar .phone-menu', text: "Switch the console to Circle at the top of the menu.", wait: 400 },
  { ...first, route: `${CIRCLE}${path}`, wait: 5000 },
];

export const CIRCLE_GUIDES: Record<string, Guide[]> = {
  [`${CIRCLE}/people`]: [
    { id: "invite", title: "Invite someone to Family Circle", words: "add wider family worker friend", steps: [
      ...circle("/people", tap("Invite someone")), field("Full name", "Write their name."), field("Username", "Choose their username."), field("Date of birth", "Add their birthday."),
      see("field:Relative", "Tick what they are to the family."), see("field:Connected through (family members)*", "Choose who they're connected through."), end("Create their account"),
    ] },
    { id: "access", title: "Share a business or fund with someone", words: "access give take back", steps: [...circle("/people", row("Click the person.", "Invite someone first. Then click their name here.")), see("tap:Add to a business", "Share a business with them here."), see("tap:Give fund access", "Or let them see a fund. Take back undoes it.")] },
  ],
  [`${CIRCLE}/requests`]: [{ id: "answer", title: "Answer a request to add or remove someone", words: "approve refuse", steps: circle("/requests", see("main", "Requests show here. Approve or refuse each one.")) }],
  [`${CIRCLE}/types`]: [{ id: "type", title: "Add a member type", words: "kind worker", steps: [...circle("/types", tap("Add a type")), field("Name", "Name it."), end("Add")] }],
  [`${CIRCLE}/shared`]: [{ id: "see", title: "See everything shared with the Circle", words: "access business fund", steps: circle("/shared", see("main", "Everything shared, and with whom.")) }],
  [`${CIRCLE}/security`]: [{ id: "device", title: "Approve a Circle phone", words: "device block sign out", steps: [...circle("/security", tap("Devices")), see("main", "Approve or block their phones here.")] }],
};
