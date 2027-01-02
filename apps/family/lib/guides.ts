/**
 * The family app's guides: how to do each thing, button by button. The Tutorial page lists them by area (tourSteps.ts
 * adds the icons); the tour engine shows them on the real screens. Plain data, so guides.test.mjs can check that every
 * button named here is really in the app and that no guide presses anything that saves, sends, pays or deletes.
 *
 * A target is a part's own label: "tap:" a button or row, "field:" something to fill in, "page:" a page in an
 * area's bottom bar, "row" the first row of a list; "tab." and "more." are the main bar and the More screen.
 * A form's last button is only shown (`end`): the person presses it themselves.
 */
import type { Guide, TourStep } from "./tour";

export type GuideArea = { id: string; label: string; meta: string; needs?: string; guides: Guide[] };

type Extra = Pick<TourStep, "go" | "needs" | "none" | "maybe">;
/** Press a button or row by its label. */
const tap = (label: string, text = `Tap ${label}.`, extra: Extra = {}): TourStep => ({ target: `tap:${label}`, text, press: true, ...extra });
/** A page in the area's bottom bar. */
const page = (label: string, text = `Tap ${label}, at the bottom.`): TourStep => ({ target: `page:${label}`, text, press: true });
/** Something to fill in or choose. */
const field = (label: string, text: string): TourStep => ({ target: `field:${label}`, text });
/** Something to notice, not pressed. */
const see = (target: string, text: string): TourStep => ({ target, text });
/** The last button: shown, never pressed. */
const end = (label: string, text = `Then tap ${label}. That's it.`): TourStep => ({ target: `tap:${label}`, text });
/** The first row of a list, opened. */
const first = (text: string, none: string): TourStep => ({ target: "row", text, press: true, none });

const tab = (name: string, label: string): TourStep => ({ go: "/home", target: `tab.${name}`, text: `Tap ${label}, at the bottom.`, press: true });
const more = (tile: string, label: string): TourStep[] => [tab("more", "More"), { target: `more.${tile}`, text: `Tap ${label}.`, press: true }];

export const GUIDE_AREAS: GuideArea[] = [
  {
    id: "home", label: "Home", meta: "What needs you, and finding things",
    guides: [
      { id: "around", title: "Find your way around", words: "start bottom bar menu", steps: [
        { go: "/home", target: "tab.home", text: "Home shows what needs you today." },
        see("tab.tasks", "What you have to do."),
        see("tab.messages", "Chats with your family."),
        see("tab.finance", "Your money, requests and investments."),
        see("tab.more", "Everything else: FamilyAI, family, property, documents, vault and more."),
        see("tap:Notifications*", "The bell shows what's new. The number is what you haven't read."),
      ] },
      { id: "search", title: "Search for anything", words: "find look", steps: [
        ...more("search", "Search"),
        field("Search everything you can see", "Type a name, a word or a number. Filters show with the results."),
      ] },
      { id: "notifications", title: "Read and clear notifications", words: "bell alerts unread", steps: [
        { go: "/home", target: "tap:Notifications*", text: "Tap the bell.", press: true },
        field("Show", "Show one kind only, such as approvals."),
        field("Read or unread", "Or only what you haven't read."),
        see("row", "Tap one to open it. Hold it to snooze or mute."),
        end("Mark all as read", "Tap here to clear them all."),
      ] },
    ],
  },
  {
    id: "tasks", label: "Tasks", meta: "Create, assign and finish",
    guides: [
      { id: "new-task", title: "Create a task", words: "add assign someone todo", steps: [
        tab("tasks", "Tasks"),
        tap("New task"),
        field("Title", "Write what needs doing."),
        field("Owned by", "Yours, or the whole family's."),
        field("Due", "Choose when it's due."),
        field("Priority", "Say how important it is."),
        see("tap:For", "Tap here to give it to someone."),
        end("Create task"),
      ] },
      { id: "do-task", title: "Finish a task", words: "done complete accept decline", steps: [
        tab("tasks", "Tasks"),
        page("Mine"),
        first("Tap the task.", "You have no tasks yet. When you do, tap one here."),
        see("tap:Accept", "If it was given to you, accept it first."),
        see("tap:Start|tap:Mark as done|tap:Mark done|tap:Submit for review", "Tap this button as you go: start it, then finish it."),
        field("Write to everyone on this task", "Ask a question or give an update here."),
      ] },
      { id: "subtasks", title: "Split a task into smaller ones", words: "subtask part break down share steps", steps: [
        tab("tasks", "Tasks"),
        page("Mine"),
        first("Tap the task.", "You have no tasks yet. When you do, tap one here."),
        see("tap:Add subtask", "Add each part here, with who does it and when it's due."),
        see("tap:Mark as done|tap:Mark done|tap:Submit for review|tap:More actions", "Finish every part first, then the task itself."),
      ] },
      { id: "change-task", title: "Change, repeat or hand over a task", words: "edit due date subtask unassign", steps: [
        tab("tasks", "Tasks"),
        page("Mine"),
        first("Tap the task.", "You have no tasks yet. When you do, tap one here."),
        tap("More actions", "Tap the three dots."),
        see("tap:Edit details", "Change the title, priority or due date."),
        see("tap:Hand it over", "Give it to someone else."),
        see("tap:Repeat", "Make it come back by itself."),
      ] },
    ],
  },
  {
    id: "messages", label: "Messages", meta: "Chats, groups, photos and voice notes",
    guides: [
      { id: "new-chat", title: "Message someone", words: "chat text start", steps: [
        tab("messages", "Messages"),
        tap("New message", "Tap New message, at the top."),
        tap("Message someone"),
        field("Search", "Type their name, then tap them. The chat opens."),
      ] },
      { id: "new-group", title: "Create a group", words: "chat people", steps: [
        tab("messages", "Messages"),
        tap("New message", "Tap New message, at the top."),
        tap("New group"),
        field("Group name", "Name the group."),
        field("Find people", "Find people and tick each one."),
        end("Create group"),
      ] },
      { id: "send", title: "Send a photo, file or voice note", words: "picture camera audio record attach", steps: [
        tab("messages", "Messages"),
        { target: "chat.first", text: "Tap a chat.", press: true, none: "You have no chats yet. Start one with New message." },
        see("chat.box", "Type a message here."),
        see("chat.mic", "Hold to record a voice note. Let go to send it."),
        tap("Send a photo or file", "Tap the paper clip."),
        see("tap:Take a photo", "Use the camera."),
        see("tap:Choose photos", "Or pick photos you have."),
        see("tap:Choose files", "Or send a file."),
      ] },
      { id: "tidy", title: "Pin, mute or archive a chat", words: "hide silence quiet", steps: [
        tab("messages", "Messages"),
        see("chat.first", "Press and hold a chat. Pin, mute and archive show up."),
        field("Show", "Show only unread, groups or direct chats."),
        see("tap:Archived", "Archived chats are here."),
      ] },
    ],
  },
  {
    id: "finance", label: "Finance", meta: "Your money, requests and investments",
    guides: [
      { id: "ask-money", title: "Ask for money", words: "request fund loan borrow", steps: [
        tab("finance", "Finance"),
        tap("New", "Tap New.", { none: "You aren't linked to a fund yet." }),
        tap("Ask for money", "Tap Ask for money.", { none: "You aren't linked to a fund yet." }),
        field("Fund", "Choose who you're asking."),
        field("Amount*", "Write how much."),
        field("What it's for", "Say what it's for."),
        field("I'll pay it back", "Turn this on if it's a loan."),
        end("Send request"),
      ] },
      { id: "claim", title: "Claim back money you spent", words: "expense refund receipt", steps: [
        tab("finance", "Finance"),
        tap("New", "Tap New.", { none: "You aren't linked to a fund yet." }),
        tap("Claim an expense", "Tap Claim an expense.", { none: "No fund takes claims from you yet." }),
        field("Which fund?", "Choose the fund to claim from."),
        field("What kind of expense?", "Choose what kind of cost it was."),
        field("Amount", "Write how much you spent."),
        field("Date spent", "Say when."),
        field("What was it for?", "Say what you bought."),
        end("Submit claim"),
      ] },
      { id: "record-money", title: "Record money in or out", words: "income expense payment transfer book add", steps: [
        tab("finance", "Finance"),
        page("Overview"),
        { target: "book.first", text: "Tap the book it belongs to.", press: true, none: "You have no books yet." },
        tap("New|tap:Record", "Tap the green button."),
        tap("Record money in or out", "Tap Record money in or out.", { maybe: true }),
        field("What happened", "Money out, money in, or moved between accounts."),
        field("Account", "Choose the account."),
        field("Category", "Choose what kind it is."),
        field("Amount*", "Write how much."),
        field("What for?", "Say what it was for."),
        { ...field("Which place is it for?", "If it is for a business or property, choose it."), maybe: true },
        { ...field("Charge", "A bank or mobile money charge shows here. Change or remove it."), maybe: true },
        end("Record"),
      ] },
      { id: "send-to-record", title: "Send money to be recorded", words: "submit place business property keeper in out", steps: [
        tab("finance", "Finance"),
        tap("New", "Tap New.", { none: "You can't send money for a place yet." }),
        see("tap:Send to be recorded", "Tap Send to be recorded. Whoever keeps the account records it."),
        field("What happened", "Money in or money out."),
        field("Amount", "Write how much."),
        field("What was it for?", "Say what it was for."),
        end("Send"),
      ] },
      { id: "record-sent", title: "Record money someone sent", words: "confirm waiting keeper place don't record", steps: [
        tab("finance", "Finance"),
        page("Requests"),
        see("tap:Sent for you to record", "Money sent for you to record is here. Tap one to record it, or not."),
        see("tap:What I sent", "What you sent is here. Tap a waiting one to take it back."),
      ] },
      { id: "new-account", title: "Add an account to a book", words: "bank mobile money momo cash", steps: [
        tab("finance", "Finance"),
        page("Overview"),
        { target: "book.first", text: "Tap the book.", press: true, none: "You have no books yet." },
        tap("Add", "Tap Add, beside Accounts.", { none: "Only a book's managers can add accounts." }),
        field("Name", "Name it, such as your bank."),
        field("Who has this money", "Choose their keeper, or a relative and who records it. Your own books don't ask."),
        field("Kind", "Bank, mobile money, cash or another place. Choose Multi-account if it's kept in more than one."),
        { ...field("Which bank", "Choose its bank, or Another one. Its charges are worked out for you."), maybe: true },
      ] },
      { id: "invest", title: "Add an investment", words: "t-bill crypto shares mine own", steps: [
        tab("finance", "Finance"),
        page("Investments"),
        tap("New"),
        tap("Add an investment"),
        field("Whose money", "Your own, or a fund's."),
        field("Kind", "Choose what kind it is."),
        field("Name", "Name it."),
        field("Where the money went", "The bank, app or person holding it."),
        field("Amount invested*", "Write how much went in."),
        field("Expected return", "Say what you expect back, if you know."),
        field("When the money can be taken", "And when you can take it out."),
        end("Add investment"),
      ] },
      { id: "invest-child", title: "Invest for a child you look after", words: "guardian minor under 18 son daughter brother sister", needs: "adult", steps: [
        ...more("family", "Family"),
        page("Directory"),
        field("Search the family", "Find the child and open their profile."),
        see("row", "On their profile, tap Invest for them. It shows if you look after their money."),
      ] },
      { id: "update-investment", title: "Update an investment", words: "value profit payout withdraw", steps: [
        tab("finance", "Finance"),
        page("Investments"),
        { target: "investment.first", text: "Tap the investment.", press: true, none: "You have no investments yet. Add one with New." },
        tap("Record", "Tap Record.", { none: "Only the people running this investment can change it." }),
        see("sheet", "Choose what happened: a new value, a payout, more money in, or money out."),
      ] },
      { id: "money-history", title: "See what came in and went out", words: "history records transactions filter", steps: [
        tab("finance", "Finance"),
        page("History"),
        field("Whose money", "Everything, or only yours."),
        field("In or out", "Money in, money out, or moves."),
      ] },
    ],
  },
  {
    id: "approvals", label: "Approvals", meta: "Decide, vote, or hand over",
    guides: [
      { id: "decide", title: "Approve or reject a request", words: "decision yes no return", steps: [
        ...more("approvals", "Approvals"),
        { target: "approval.first", text: "Tap a request to read it.", press: true, none: "Nothing is waiting for you." },
        see("tap:Approve", "Say yes."),
        see("tap:Approve with conditions", "Or yes, if something is done first."),
        see("tap:Return", "Or send it back to be changed."),
        see("tap:Reject", "Or say no. You'll be asked why."),
      ] },
      { id: "stand-in", title: "Let someone decide while you're away", words: "holiday delegate cover", steps: [
        ...more("approvals", "Approvals"),
        tap("Away? Choose someone to stand in|tap:Change who stands in for you", "Tap this button."),
        tap("Choose someone to stand in"),
        field("Search", "Find them, tap them, then say until when."),
      ] },
      { id: "private-access", title: "Answer a request to see something private", words: "consent share refuse revoke", steps: [
        ...more("private-access", "Private access"),
        { target: "access.first", text: "Tap the request.", press: true, none: "Nobody has asked. Requests show up here." },
        see("tap:Answer consent request", "Tap here to share it, or refuse."),
        see("tap:Revoke access now", "Take access back at any time."),
      ] },
    ],
  },
  {
    id: "family", label: "Family", meta: "People and the family tree",
    guides: [
      { id: "add-person", title: "Add a person", words: "new member child baby relative", steps: [
        ...more("family", "Family"),
        tap("Add person"),
        field("Legal name", "Write their full name."),
        field("Living or remembered", "Say if they are living."),
        field("Date of birth (optional)", "Their birthday, if you know it."),
        field("Gender", "Their gender."),
        see("tap:Related to", "Choose who they are related to, then say how."),
        end("Add person"),
      ] },
      { id: "add-relationship", title: "Say how two people are related", words: "half sibling adopted partner wife husband mother father", steps: [
        ...more("family", "Family"),
        page("Directory"),
        { target: "member.first", text: "Tap one of the two people.", press: true, none: "Nobody is listed yet." },
        tap("Person actions", "Tap the three dots."),
        tap("Add a relationship", "Tap Add a relationship.", { none: "Only some people can change this. Ask the family manager." }),
        see("tap:Who", "Choose the other person. Then say how they are related."),
        end("Add relationship"),
      ] },
      { id: "tree", title: "Use the family tree", words: "ancestors whole zoom", steps: [
        ...more("family", "Family"),
        page("Tree"),
        see("family.tree", "Tap anyone to move to them. Tap the middle one for their profile."),
        see("tap:Find me", "Come back to yourself."),
        end("Whole tree", "See everyone. It opens sideways: pinch to zoom, tap the cross to come back."),
      ] },
      { id: "edit-me", title: "Change your own details", words: "profile name birthday work photo", steps: [
        ...more("me", "Me"),
        tap("Your details"),
        field("Full name", "Your full name."),
        field("Known as", "What people call you."),
        field("Lives in", "Where you live."),
        end("Save"),
      ] },
      { id: "correct", title: "Correct a detail or add a life event", words: "wrong mistake birth marriage death", steps: [
        ...more("family", "Family"),
        page("Directory"),
        { target: "member.first", text: "Tap the person.", press: true, none: "Nobody is listed yet." },
        tap("Person actions", "Tap the three dots."),
        see("tap:Correct a detail", "Something is wrong? Send the right one."),
        see("tap:Add a life event", "A birth, a wedding, a graduation or another event."),
      ] },
      { id: "confirm", title: "Confirm people and relationships", words: "review pending waiting", steps: [
        ...more("family", "Family"),
        page("Review"),
        see("row", "Tap a name to confirm it or correct it."),
      ] },
      { id: "child-money", title: "Let a child see money amounts", words: "guardian minor under 18 show hide", needs: "adult", steps: [
        ...more("family", "Family"),
        page("Directory"),
        field("Search the family", "Find the child and open their profile."),
        see("row", "Under Money on their profile, choose which amounts they can see."),
      ] },
    ],
  },
  {
    id: "calendar", label: "Calendar", meta: "Events, invites and reminders",
    guides: [
      { id: "new-event", title: "Add an event and invite people", words: "meeting party reminder repeat", steps: [
        ...more("calendar", "Calendar"),
        tap("New event"),
        field("Title", "Name the event."),
        field("Calendar", "Choose which calendar it goes on."),
        field("Find people", "Invite people here."),
        field("Date", "Choose the day."),
        field("Starts", "And the time."),
        field("Repeat", "Make it come back every week, month or year."),
        see("tap:Change the reminders", "It reminds people up to a day before. Tap here for other times."),
        { target: "tap:Add event*", text: "Then tap here to add it. That's it." },
      ] },
      { id: "reply", title: "Answer an invitation", words: "yes maybe no attend", steps: [
        ...more("calendar", "Calendar"),
        page("Invites"),
        { target: "field:Your answer to*", text: "Tap Yes, Maybe or No." },
        see("row", "Tap an event to see who else is coming."),
      ] },
      { id: "phone-calendar", title: "Show family events in your phone's calendar", words: "sync google", steps: [
        ...more("calendar", "Calendar"),
        page("Calendars"),
        see("tap:Add family events to my phone's calendar", "Tap here to add them."),
      ] },
    ],
  },
  {
    id: "documents", label: "Documents", meta: "Add, find and open",
    guides: [
      { id: "add-document", title: "Add a document", words: "upload file scan pdf", steps: [
        ...more("documents", "Documents"),
        tap("Add a document", "Tap Add a document, at the top."),
        field("Choose a file", "Choose the file on your phone."),
        field("Title", "Name it."),
        field("Owned by", "Yours, or the family's."),
        field("Category", "Choose what it is."),
        end("Upload"),
      ] },
      { id: "open-document", title: "Find, open or save a document", words: "download share pdf", steps: [
        ...more("documents", "Documents"),
        field("Search documents", "Type part of its name."),
        field("Whose", "Yours, the family's, or everything."),
        { target: "document.first", text: "Tap the document.", press: true, none: "There are no documents yet." },
        see("tap:Save to phone", "Keep a copy on this phone."),
        see("tap:Open or share", "Read it, or send it on."),
      ] },
    ],
  },
  {
    id: "contacts", label: "Contacts", meta: "Who to call, text or email",
    guides: [
      { id: "add-contact", title: "Add a contact", words: "phone number doctor plumber", steps: [
        ...more("contacts", "Contacts"),
        tap("Add a contact", "Tap Add a contact, at the top."),
        field("Name", "Write their name."),
        field("Whose contact", "Only yours, or the family's."),
        field("Mobile (optional)", "Their number."),
        end("Add contact"),
      ] },
      { id: "call-contact", title: "Call, text or email someone", words: "phone whatsapp", steps: [
        ...more("contacts", "Contacts"),
        field("Search contacts", "Type their name."),
        { target: "contact.first", text: "Tap the contact.", press: true, none: "There are no contacts yet." },
        see("contact.reach", "Call, text or email from here."),
        see("tap:Contact actions", "Change their details, or make them an emergency contact."),
      ] },
    ],
  },
  {
    id: "circle", label: "Circle", meta: "People you bring into the Circle", needs: "adult",
    guides: [
      { id: "invite", title: "Invite someone to the Circle", words: "friend qr code outsider", steps: [
        ...more("circle", "Circle"),
        tap("Invite someone"),
        field("Their full name", "Write their name."),
        field("Who they are", "Choose who they are to you."),
        end("Show the QR code", "Tap here. They scan the code with their phone."),
      ] },
      { id: "circle-remove", title: "See or remove your Circle people", words: "shared removal", steps: [
        ...more("circle", "Circle"),
        { target: "circle.first", text: "Tap the person.", press: true, none: "Nobody is in your Circle yet." },
        see("tap:Open messages", "Read your messages with them."),
        see("tap:Ask for removal", "Ask for them to be taken out."),
      ] },
    ],
  },
  {
    id: "property", label: "Property and business", meta: "Register, repair and record",
    guides: [
      { id: "add-property", title: "Register land or a house", words: "building plot new", steps: [
        ...more("property", "Property"),
        tap("Register a property", "Tap Register a property.", { none: "Only some people can register property." }),
        see("tap:Private", "Private is only yours. Family is seen by the family. Tap the i to read more."),
        tap("Family", "Tap Family."),
        field("Property name", "Name it."),
        tap("More", "Type, town and address are under More."),
        end("Submit for review"),
      ] },
      { id: "report-problem", title: "Report a problem with a property", words: "repair broken maintenance leak", steps: [
        ...more("property", "Property"),
        { target: "property.first", text: "Tap the property.", press: true, none: "There are no properties yet." },
        page("Upkeep"),
        tap("Report", "Tap Report."),
        field("Problem", "Choose what kind of problem."),
        field("Priority", "Say how urgent it is."),
        field("What's wrong", "Describe it."),
        end("Report"),
      ] },
      { id: "property-parts", title: "Add floors, rooms or furniture", words: "hotel building room bed equipment parts wing", steps: [
        ...more("property", "Property"),
        { target: "property.first", text: "Tap the property.", press: true, none: "There are no properties yet." },
        { target: "page:Parts|page:More", text: "Tap Parts, at the bottom. It may be under More.", press: true },
        tap("Parts", "Tap Parts.", { maybe: true }),
        see("tap:Add", "Add a building, floor or room. Tap one to see what is inside."),
        see("tap:Furniture and equipment", "What is in it is listed below the rooms."),
      ] },
      { id: "building-work", title: "Follow building work", words: "construction contractor stage budget cost limit", steps: [
        ...more("property", "Property"),
        { target: "property.first", text: "Tap the property.", press: true, none: "There are no properties yet." },
        page("More"),
        tap("Building work", "Tap Building work.", { none: "Building work isn't open to you on this property." }),
        see("tap:Add building work|tap:Add", "Start a project here with a limit, then add its stages, costs, photos and papers."),
      ] },
      { id: "run-property", title: "Let a business run a property", words: "operator hotel lease rent manage", steps: [
        ...more("property", "Property"),
        { target: "property.first", text: "Tap the property.", press: true, none: "There are no properties yet." },
        page("More"),
        tap("Run by a business", "Tap Run by a business.", { none: "Only the owner's side can do this." }),
        see("tap:Offer it to a business", "Offer it here. The business accepts on its own page."),
      ] },
      { id: "add-business", title: "Register a business", words: "company new", steps: [
        ...more("business", "Business"),
        tap("Register a business", "Tap Register a business.", { none: "Only some people can register a business." }),
        see("tap:Private", "Private is only yours. Family is seen by the family. Tap the i to read more."),
        tap("Family", "Tap Family."),
        field("Business name", "Name it."),
        tap("More", "Structure, industry and country are under More."),
        end("Submit for review"),
      ] },
      { id: "set-up-book", title: "Set up a place's book", words: "money account keeper approver finance business property", steps: [
        ...more("business", "Business"),
        { target: "business.first", text: "Tap the business.", press: true, none: "There are no businesses yet." },
        page("Money"),
        tap("Set up its book", "Tap Set up its book.", { none: "Its book is set up already, or you can't set one up." }),
        field("Name of the account", "Name the first account."),
        field("Kind of account", "Bank, cash, savings or mobile money."),
        see("tap:More options", "Who keeps the money and who approves are under More options."),
        end("Set it up"),
      ] },
      { id: "business-look", title: "See a business's projects and owners", words: "contracts shares documents", steps: [
        ...more("business", "Business"),
        { target: "business.first", text: "Tap the business.", press: true, none: "There are no businesses yet." },
        see("page:Projects", "Its projects."),
        see("page:Contracts", "Its contracts."),
        see("page:Ownership", "Who owns what share."),
        see("page:More", "People, money, documents, and editing or deleting it."),
      ] },
    ],
  },
  {
    id: "deals", label: "Deals", meta: "One-off deals with partners",
    guides: [
      { id: "start-deal", title: "Start a deal", words: "partners land buy sell invest one-off", steps: [
        ...more("deals", "Deals"),
        tap("Start a deal", "Tap Start a deal."),
        see("tap:Private", "Private is only yours and your partners'. Family is seen by the family."),
        tap("Family", "Tap Family."),
        field("Deal name", "Name it."),
        tap("More", "Dates, how profit is shared and the book are under More."),
        end("Make the deal"),
      ] },
      { id: "deal-money", title: "Add money to a deal", words: "put in cost money back share paid", steps: [
        ...more("deals", "Deals"),
        { target: "deal.first", text: "Tap the deal.", press: true, none: "There are no deals yet." },
        page("Money"),
        see("tap:Add money", "Tap Add money to record money in, a cost, or money back."),
        see("page:Partners", "Partners and what each one put in."),
        see("page:More", "Closing, undoing, editing and deleting it."),
      ] },
      { id: "close-deal", title: "Close a deal", words: "finish figures confirm profit", steps: [
        ...more("deals", "Deals"),
        { target: "deal.first", text: "Tap the deal.", press: true, none: "There are no deals yet." },
        page("More"),
        tap("Close the deal", "Tap Close the deal.", { none: "Only the person who runs a deal can close it." }),
        end("Send the figures", "Then tap Send the figures. Partners confirm them."),
      ] },
    ],
  },
  {
    id: "households", label: "Households", meta: "Shopping, repairs, visits and meals",
    guides: [
      { id: "household-add", title: "Add shopping, a repair or a visit", words: "list groceries broken guest home", steps: [
        ...more("households", "Households"),
        { target: "household.first", text: "Tap your household.", press: true, none: "You aren't in a household yet." },
        tap("Add"),
        see("tap:Add to the shopping list", "Something to buy."),
        see("tap:Report a repair", "Something broken."),
        see("tap:Plan a visit", "Someone coming to stay."),
      ] },
      { id: "household-task", title: "Add a household task", words: "chore job home clean give", steps: [
        ...more("households", "Households"),
        { target: "household.first", text: "Tap your household.", press: true, none: "You aren't in a household yet." },
        tap("New task"),
        see("tap:Create task", "Say what it is and who it's for, then save it."),
      ] },
      { id: "household-do", title: "See what to do at home", words: "chores routine meals", steps: [
        ...more("households", "Households"),
        { target: "household.first", text: "Tap your household.", press: true, none: "You aren't in a household yet." },
        see("page:Today", "What to do today."),
        see("page:Home", "Shopping, supplies and meals."),
        see("page:Upkeep", "Repairs and meters."),
        see("page:People", "Who lives here, and the house rules."),
      ] },
    ],
  },
  {
    id: "education", label: "Education", meta: "Schools, results and funding",
    guides: [
      { id: "add-school", title: "Add a school, course or result", words: "university certificate skill goal", steps: [
        ...more("education", "Education"),
        tap("Add"),
        see("tap:A school, course or qualification", "Something you study or finished."),
        see("tap:A scholarship or funding", "Funding others can apply for."),
        see("tap:Find a mentor", "Ask someone to guide you."),
      ] },
      { id: "share-education", title: "Choose who sees your education", words: "private share", steps: [
        ...more("education", "Education"),
        page("Mine"),
        see("tap:Share with the whole family", "Let everyone see it."),
        see("tap:Share with one person", "Or only one person."),
      ] },
    ],
  },
  {
    id: "welfare", label: "Welfare", meta: "Emergencies and support",
    guides: [
      { id: "emergency", title: "Report an emergency", words: "accident danger help urgent", steps: [
        ...more("welfare", "Welfare"),
        page("Emergencies"),
        tap("Report an emergency", "Tap the red button."),
        field("What happened", "Choose what happened."),
        field("Immediate danger", "Say if someone is in danger now."),
        field("Where", "Where it is."),
        field("Help needed", "And what help you need."),
        { target: "sheet.end", text: "Then send it. The family is told at once." },
      ] },
      { id: "support", title: "Ask for support", words: "help money health counselling private", steps: [
        ...more("welfare", "Welfare"),
        page("Support"),
        tap("Ask for support"),
        field("Who is it for", "You, or someone else."),
        field("Kind of need", "Choose what kind of help."),
        field("Short summary", "Say it in a few words."),
        field("Confidential", "Yes keeps it to the few who help."),
        end("Send"),
      ] },
      { id: "emergency-contact", title: "Add an emergency contact", words: "next of kin", steps: [
        ...more("welfare", "Welfare"),
        page("Contacts"),
        tap("Add"),
        field("Name", "Their name."),
        field("Phone", "Their number."),
        field("Tell them in an emergency", "Yes means they are told."),
        end("Add contact"),
      ] },
    ],
  },
  {
    id: "reports", label: "Reports and workflows", meta: "Figures, boards and checklists",
    guides: [
      { id: "new-report", title: "Make a report", words: "figures chart summary", steps: [
        ...more("reports", "Reports"),
        tap("New report", "Tap New report, at the top."),
        see("row", "Choose one. It opens with its figures filled in."),
      ] },
      { id: "workflow", title: "Start a step-by-step checklist", words: "workflow process", steps: [
        ...more("workflows", "Workflows"),
        tap("Start a workflow", "Tap Start a workflow, at the top."),
        see("row", "Choose one, then who takes part, or start on your own."),
      ] },
      { id: "family-log", title: "See or dispute what an admin changed", words: "log history", steps: [
        ...more("family-log", "Family log"),
        field("Show", "Show only admin changes."),
        see("log.first", "Tap a change to read it, or to dispute it."),
      ] },
    ],
  },
  {
    id: "vault", label: "Vault", meta: "Passwords and secrets",
    guides: [
      { id: "vault-open", title: "Open your vault", words: "password secret passphrase unlock fingerprint", steps: [
        ...more("vault", "Vault"),
        field("Vault passphrase", "Type your vault passphrase. Nobody can reset it for you."),
        see("tap:Unlock", "Then tap Unlock."),
        see("tap:Unlock with fingerprint or face", "Or use your fingerprint."),
        see("tap:Forgot it? Use your recovery kit", "Forgot it? Your recovery kit opens it."),
      ] },
      { id: "vault-add", title: "Save a password or secret", words: "add item login card note", steps: [
        ...more("vault", "Vault"),
        { target: "tap:Add an item", text: "Tap Add an item, then choose what it is.", press: true, none: "Unlock your vault first. Then tap Add an item." },
      ] },
      { id: "vault-inherit", title: "Choose who gets your vault one day", words: "inherit heir death", steps: [
        ...more("vault", "Vault"),
        { target: "tap:Who inherits your vaults", text: "Tap here to choose who.", press: true, none: "Unlock your vault first. Then tap Who inherits your vaults." },
      ] },
    ],
  },
  {
    id: "me", label: "Me and settings", meta: "Account, alerts and security",
    guides: [
      { id: "password", title: "Change your password or username", words: "sign in security", steps: [
        ...more("me", "Me"),
        see("tap:Change username", "Change your username here."),
        tap("Change password"),
        field("Current password", "Your password now."),
        field("New password", "The new one."),
        field("New password again", "Once more."),
        end("Change password"),
      ] },
      { id: "photo", title: "Change your photo", words: "picture profile", steps: [
        ...more("me", "Me"),
        see("me.photo", "Tap your photo to change or remove it."),
      ] },
      { id: "alerts", title: "Choose when you're notified", words: "notifications quiet hours mute silent sound", steps: [
        ...more("me", "Me"),
        field("Phone notifications", "Turn notifications on or off."),
        field("Quiet hours", "No sounds between two times, such as at night."),
      ] },
      { id: "look", title: "Change light or dark", words: "theme appearance colour", steps: [
        ...more("me", "Me"),
        field("Appearance", "Choose how the app looks."),
      ] },
      { id: "update", title: "Update the app", words: "new version install upgrade", steps: [
        ...more("me", "Me"),
        tap("App update"),
        end("Check for updates|tap:Check again|tap:Update|tap:Install|tap:Open settings|tap:Carry on|tap:Cancel", "If there's a newer version, tap Update, then Install."),
      ] },
      { id: "devices", title: "Remove a lost phone", words: "device stolen revoke session sign out", steps: [
        ...more("me", "Me"),
        see("me.devices", "Tap the phone you lost, then Revoke this device."),
      ] },
      { id: "two-step", title: "Turn on two-step sign-in", words: "authenticator security code", steps: [
        ...more("me", "Me"),
        see("tap:Authenticator app is off|tap:Authenticator app is on", "Tap here and follow the steps."),
      ] },
      { id: "sign-out", title: "Sign out", words: "leave log out", steps: [
        ...more("me", "Me"),
        end("Sign out", "Tap Sign out, at the bottom of this page."),
      ] },
    ],
  },
  {
    id: "assistant", label: "FamilyAI", meta: "Ask, briefings, reminders and memory",
    guides: [
      { id: "ai-ask", title: "Ask FamilyAI", words: "question chat assistant ai", steps: [
        tab("ai", "Assistant"),
        { target: "ai.ask", text: "Tap here.", press: true, none: "Turn the assistant on, lower on this page. Then you can ask." },
        field("Your question", "Type what you want to know, or what you want done."),
        end("Ask"),
      ] },
      { id: "ai-briefing", title: "See your briefings", words: "daily morning summary history", steps: [
        tab("ai", "Assistant"),
        see("tap:See the latest briefing|tap:Daily briefing", "The last 30 days are here. Daily briefing turns it on and sets the time."),
      ] },
      { id: "ai", title: "Choose what FamilyAI may do", words: "assistant allow memory switch", steps: [
        ...more("ai", "FamilyAI"),
        field("Assistant", "Turn FamilyAI on or off."),
        field("Let FamilyAI do things", "Let it do things for you. It asks you first."),
      ] },
      { id: "ai-apps", title: "Unlink the FamilyAI app", words: "linked apps phone", steps: [
        ...more("ai", "FamilyAI"),
        { target: "field:Let FamilyAI do things|field:Assistant", text: "The linked apps are below. Tap one to unlink it." },
      ] },
    ],
  },
  {
    id: "officer", label: "Officer", meta: "Cases and responsibilities", needs: "officer",
    guides: [
      { id: "officer-cases", title: "Handle a case or emergency", words: "welfare incident respond", steps: [
        ...more("officer", "Officer"),
        { target: "officer.first", text: "Tap the case or emergency.", press: true, none: "Nothing is waiting for you." },
        see("tap:Case actions|tap:Coordinate|tap:Acknowledge, I'm on it", "What you can do is here."),
      ] },
    ],
  },
  {
    id: "history", label: "Family history", meta: "Stories and the archive",
    guides: [
      { id: "tell-story", title: "Tell a family story", words: "memory story write remember", steps: [
        ...more("history", "Family history"),
        tap("Tell a story", "Tap Tell a story, at the top."),
        field("Who is it about", "Choose who the story is about."),
        field("A title", "Give it a title."),
        field("The story", "Write it as you would tell it."),
        end("Save story"),
      ] },
      { id: "search-archive", title: "Find a picture or paper", words: "photo archive old pictures letters", steps: [
        ...more("history", "Family history"),
        tap("Pictures and papers", "Tap Pictures and papers."),
        field("Search the archive", "Type a name or a word."),
      ] },
    ],
  },
  {
    id: "services", label: "Services", meta: "Apps, providers and subscriptions",
    guides: [
      { id: "suggest-app", title: "Suggest an app", words: "app software tool recommend", steps: [
        ...more("services", "Services"),
        tap("Suggest an app", "Tap Suggest an app, at the top."),
        field("Name", "Write its name."),
        field("What it is for", "Say what it is for."),
        end("Suggest"),
      ] },
      { id: "ask-service", title: "Ask for something", words: "request approve provider subscription", steps: [
        ...more("services", "Services"),
        tap("Requests", "Tap Requests."),
        tap("Ask for something", "Tap Ask for something, at the top."),
        field("What for", "Choose what you need."),
        field("Why", "Say why."),
        end("Send"),
      ] },
    ],
  },
  {
    id: "relationships", label: "Relationships", meta: "People and organisations the family knows",
    guides: [
      { id: "log-interaction", title: "Log a call or visit", words: "interaction call visit follow up", steps: [
        ...more("relationships", "Relationships"),
        { target: "relationship.first", text: "Tap who it was with.", press: true, none: "Nobody is listed yet." },
        tap("Log an interaction", "Tap Log an interaction.", { none: "You can only read this one." }),
        field("What happened", "Write what happened."),
        end("Log it"),
      ] },
      { id: "set-reminder", title: "Set a follow-up reminder", words: "remind follow-up later", steps: [
        ...more("relationships", "Relationships"),
        { target: "relationship.first", text: "Tap who it is for.", press: true, none: "Nobody is listed yet." },
        tap("Set a reminder", "Tap Set a reminder.", { none: "You can only read this one." }),
        field("Remind me to", "Say what to do."),
        field("On", "Pick the day."),
        end("Set it"),
      ] },
    ],
  },
  {
    id: "governance", label: "Meetings and votes", meta: "Meetings, elections and rules",
    guides: [
      { id: "meeting-answer", title: "Say whether you'll come to a meeting", words: "meeting attend rsvp council", steps: [
        ...more("governance", "Meetings and votes"),
        { target: "tap:Next meeting", text: "Tap the next meeting.", press: true, none: "No meeting is coming up." },
        see("tap:I'll be there|tap:I can't come", "Choose one. You can change it."),
      ] },
      { id: "election", title: "Put someone forward or vote", words: "election nominate vote candidate office", steps: [
        ...more("governance", "Meetings and votes"),
        tap("Elections", "Tap Elections."),
        { target: "election.first", text: "Tap the election.", press: true, none: "No election is open." },
        see("tap:Put someone forward|tap:Vote", "Put someone forward, or vote when it is open."),
      ] },
    ],
  },
];
