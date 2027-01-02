# Changelog

What changed in each version, for people who use or run FamilyOS. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.99.0] - 2027-01-02

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Ask to live in someone's private home.** A household's organiser asks a person, who says yes by choosing one of their homes or a part
  of it, or says no. Asking never shows whether that person owns a home.
- People in the household see "Your home". Its name, address and value stay with those who may see that property.
- Either side can mark the household as moved out, and the other side is told.

### Changed

- A private home that was linked to a household before, or made private since, is no longer named to people who can't see it, and the
  household's history doesn't name it from now on.

## [0.98.0] - 2027-01-02

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Household tasks.** A task can belong to a household, and everyone who lives there sees it, in Tasks and on the household's page.
  Anyone living there can add one, take one that nobody has, or give it to someone.
- Staff and guests see only the tasks they were given, and can give one back.
- A task can be for someone who doesn't use the app: an organiser gets it, and it says who to pass it on to.
- Another person in the household can check a task when it is done. Nobody checks their own work.
- When someone moves out, their open household tasks go back to the household.
- The console's task list can show one household, or the family's and every household's together.

## [0.97.0] - 2027-01-02

### Changed

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Raising the upkeep limit of a family property needs a yes from one other adult.** Repairs up to that limit need no second yes, and new
  building projects start with it, so one person could raise it and then approve anything. Lowering it is still free, and a private property's
  owner still decides alone.
- The property's page shows a raise that is waiting, and who can answer it. If the property becomes private meanwhile, the request ends.
- Asking to make a private property a family one now says what its upkeep limit is, so the family knows what it agrees to.

### Fixed

- Saving a property's details from an old form no longer puts back an upkeep limit that someone changed meanwhile.
- An amount that is far too large, or not a number, is refused with a clear message.

## [0.96.0] - 2027-01-02

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **A business can run a property, or part of it, for its owner.** The owner's side offers it, and the business accepts on its own page, under
  **Places it runs**. It can have the same owner, rent the place, or manage it for the owner.
- The business handles the rooms, furniture, tenants and small repairs in its part, up to the repair limit you agree. It can't sell or share the
  property, and it can't see its value, papers or money.
- **Rent between the two**: the business pays from its own book, and the owner's side confirms it before recording it in theirs. Neither sees the
  other's book.
- The agreement ends when either side ends it, or on its date. Its rent ends with it.

## [0.95.0] - 2027-01-02

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Building work** on a property: a project with its stages, the costs agreed for each, and the payments made.
- **One limit for the whole project.** On a family property, each new cost past the limit waits for a yes from one other adult, and so does
  raising the limit. Splitting a job into smaller ones changes nothing. On a private property its owner decides alone.
- Every payment is made against an agreed cost, and never for more than is left of it. Someone who can't record the property's money asks for a
  payment instead, and the person who keeps the money pays it or says why not.
- Photos, plans, permits, quotes and receipts sit with the project. Quotes and receipts show only to people who may see its money.
- **Finance** shows what was spent on building on its own line. It isn't counted as a running cost.

## [0.94.0] - 2027-01-02

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Furniture and equipment**, room by room: what it is, how many, its condition, whose it is and where it was bought. Move some or all of it
  to another room, and see where it has been.
- **Room check**: go through a room and mark what is good, worn, broken or missing. The last checks stay in the room's history.
- **Templates**: save what a room holds and use it for the next ones, so twenty hotel rooms don't have to be typed in one by one.
- An appliance of a household can be placed in a room. It stays the household's, and leaves with it.
- What a thing is worth shows only to the owner's side, the people with the money, and whoever it belongs to. It is never counted in Finance.

## [0.93.0] - 2027-01-02

### Added

**To update:** update the server, build the console and the family web app, and publish the family app again.

- **Give someone access to one property, or to one part of it**, such as a floor or a room. Choose what they can do there: see it, or look after
  repairs, tenants or inspections, or change its details. It can end by itself on a date you choose.
- Someone with access to one part learns nothing about the rest: not the other rooms, the value, the money, the papers or who else has access.
- Money and papers belong to the whole property, so they can't be given for one part.
- The family app has an **Access** page for the owner. Until now only the console had one.

### Fixed

- Access given for chosen parts opened the whole property. It now opens only those parts.

## [0.92.0] - 2027-01-02

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Parts of a property**: buildings and small houses, their floors, and the rooms on them, opened one level at a time. Add one, or a whole row
  such as Room 101 to Room 120 in one go. Rename, move or close a part later. Moving one keeps everything recorded on it.
- A part can't be moved or closed while someone lives there, it has a tenant, or a repair or inspection there isn't finished. The page says why.
- **Hotel or guest house** is a type of property, and the type can be changed later.
- Report a problem straight from the room it is in.

### Changed

- Photos added to a property, a business or a household are made smaller and lose their location, and each takes up to 40. A photo must be a
  JPEG, PNG or WebP picture. Papers and scans stay exactly as they were added.

## [0.91.0] - 2027-01-01

### Added

**To update:** back up, update the server and run its database step, build the console and the family web app, and publish the family app.

- **A death can be recorded when only one other adult is left.** Until now that was impossible, because a second person had to confirm it. The one
  who reported it can now confirm it after 72 hours, with proof the console has accepted, and only if the person's account wasn't used meanwhile.
- The person is told at once when this happens, and has an **I'm alive** button that stops a mistaken report.
- An adult who was suspended, or taken out of the family in the last 30 days, still counts as someone who could confirm it.
- The console opens the proof under **Members → Review** and accepts it, or says what is wrong.

### Fixed

- A mistaken report about someone who is suspended can be seen and stopped by that person.
- A family vote about a death that nobody else could vote in is no longer opened. It would have waited for ever.

## [0.90.0] - 2027-01-01

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again.

- **Deals**: one piece of business with partners, such as buying land together and selling it again. Write down what each one put in, what it cost
  and what came back. Closing it works out what everyone gets.
- **Private or family.** A private deal is known only to its owner and the partners they name, not even to the console. The family can see that a
  family deal exists, but its money only if they are in it or run it.
- Profit is shared by the money each put in, in equal parts, or by percentages you agree. A loss can be shared another way.
- Partners from the family confirm the figures, and for a family deal an adult who isn't a partner approves them. Then each share is paid out.
- Its money goes through a book you choose, and waits for the keeper like all other money. When a partner holds the money,
  what you put in is kept as an investment.
- **Finance** shows what is in deals and what is held for partners, apart from your funds.
- Reminders a week before a deal ends, on the day, and every three days while it stays open.
- A private deal passes on like a private business or property.
- Two tutorials, and a guide: [docs/deals.md](docs/deals.md).

## [0.89.0] - 2027-01-01

### Added

**To update:** build the console and the family web app, and publish the family app again. The server doesn't change.

- **History for one account.** Choose a fund, then one of its accounts. An account kept in several places can be chosen as a whole, or one place
  at a time. It works in the family app, on a fund's own page, and in the console.

## [0.88.0] - 2027-01-01

### Added

**To update:** update the server and run its database step, build the console and the family web app, and publish the family app again.

- **Dispute a decision**: one yes or no is enough for a money request, a payment or a claim. Another approver who thinks it was wrong can now
  dispute it, with a reason, for 30 days.
- The console keeps the decision or changes it, under **Activity → Disputes**. If the person behind the console is part of it, the family votes.
- While a dispute is open, an approved payment that hasn't gone out waits. Money already sent stays where it is and is put right by hand.
- A fund's page in the family app lists what was decided lately and why.

### Changed

- Whoever runs the console is told when they sit out a family vote, and why.
- A family vote on a dispute can't be called off, and a question asked during it no longer keeps it open past its deadline.

## [0.87.0] - 2027-01-01

### Added

**To update:** update the server. Nothing else changes.

- **Money recorded in a family fund is no longer silent.** Keepers, managers and approvers hear who recorded how much, what for and in which
  account. Every other member of the fund hears only that something was recorded. Corrected, undone and changed charges are told too.
- Under-18s always get the general notice. A personal book tells nobody, and neither is anyone in Family Circle told.
- **Managers hear that something waits for an approver**: a payment, a money request, a claim, a loan or a change to a record. There is nothing
  for them to do, and the notice says who decides.

### Changed

- Nobody hears twice about the same money, and someone with two accounts hears once.

## [0.86.0] - 2027-01-01

### Added

**To update:** before you update, give every account of a family fund a keeper (**Finance → the fund → Accounts**). Afterwards no money can
leave an account nobody keeps. Then update the server, build the console and the family web app, and publish the family app again.

- **Any keeper releases an approved claim.** Whoever approves an expense claim no longer picks the account. Every keeper of the fund hears that
  it's ready, and the first one to release it picks one of their own accounts.
- A keeper whose own claim was approved by someone else can release it. The record says "paid to themselves".
- If nobody can release a claim, the fund's managers are told to choose a keeper.

### Changed

- **Claiming an expense asks for the fund first**, then for the kind of expense, each with a search.
- **Only a keeper takes money out of a family fund.** While nobody keeps an account, no approver, manager or console can spend from it. Undoing
  a wrong record still works. Personal books are as before.
- Nobody approves a payment that refunds their own claim.
- A claim's payment shows the person's name, not their username.

## [0.85.0] - 2027-01-01

### Added

**To update:** back up first, then update the server and run its database step, build the console and the family web app, and publish the
family app again. Apps that aren't updated keep recording money without charges, as before.

- **Bank and mobile money charges**: a form that sends money out shows what the bank or network takes, and what leaves the account in all.
  Change it, remove it, or add one. Saving never waits long for it.
- The charge is its own small cost, joined to its payment: confirmed, undone, disputed and corrected with it. A debt of 100 paid with a
  charge of 1 is still 100 paid. It can be added to a record later too.
- **Finance → Banks and mobile money** in the console holds the family's own list and what each one charges, in steps. It starts empty,
  because banks differ from country to country. An account can have charges of its own.
- An account can say which bank or network it is with. A new one is added as you save the account.

### Changed

- The category "Bank and service fees" is now "Bank and mobile money charges", unless someone had renamed it.
- Correcting a record keeps the exchange rate typed on it, unless its date or currency changed.

## [0.84.0] - 2027-01-01

### Added

**To update:** update the server and run its database step, build the console and the family web app, and publish the family app again.

- **Send to be recorded**: someone who runs a business or property but has no access to its book sends a sale or a cost. Whoever keeps the
  account, or manages the book, records it or says why not. Nothing is in the book until they do.
- In the family app it is under **Finance → New**, or on the business's or property's **Money** page. What you sent and what waits for you are
  under **Finance → Requests**. The console shows both too.
- **Set up its book** on a business or property without one: name the account and its kind, and the book is ready. Who keeps the money and who
  approves payments are under **More options**. Whoever runs a family one may do it, without asking for finance rights first.
- Three short tutorials: sending money, recording what someone sent, and setting up a book.

## [0.83.0] - 2027-01-01

### Added

**To update:** back up first, update the server and run its database step, build the console and the family web app, and publish the family app again.

- Several businesses and properties can **share one book**. Each shows only its own money.
- **Which place is it for?** on money in, money out, payments, claims and regular payments. Choose one place, or split the amount between
  several. It can be changed later from the record, and it follows a claim or a regular payment when it is paid.
- **Who can open this book** on a book's page: let someone look or manage, or take it away again.
- The console sees and records in the books of family businesses and properties. It never approves payments or keeps an account there, and
  sees nothing of a private one.

### Changed

- A business or property that kept its money in a family fund shows only what is marked as its own, no longer the whole fund. Rent, repairs
  and deposits recorded before are marked for their property by the update. Mark other earlier records from their own page.
- Searches, the money export and lists never give away the name of a private business or property to someone who can't see it.

### Good to know

- The database step that lets places share a book can't simply be undone once two places share one. Back up first.

## [0.82.0] - 2027-01-01

### Added

**To update:** update the server and run its database step, build the console and the family web app, and publish the family app again.

- **Who takes over**, under **More** on a private business or property: name people in order, for that one or for everything private. Each
  person is asked and can say no. They don't learn its name.
- If its owner dies or leaves the family, it is put on hold. After 72 hours it is offered to the first person named, then to the next.
  With nobody named, the console and one other adult choose together. A mistake that is corrected gives it back.
- While its owner is seriously ill, the first person named looks after it day to day, without being able to sell, share or delete it.
- At 18, a young person takes over the private business, property and money a guardian looked after for them.

## [0.81.0] - 2027-01-01

### Added

**To update:** update the server and run its database step, build the console and the family web app, and publish the family app again.

- A business or a property is **private** or **family**, and you choose when you register it. Nobody approves a private one, and nobody else
  sees it: not the rest of the family, not administrators, not the console. Only its owner and the people they add do. A property that
  belongs to a business follows that business.
- Ask to make a private one a family one, to make a family one private, or to delete one. The page says first who will answer and what
  happens. Deleting a family one needs the console and one other adult. If you are the only adult, it goes ahead after 7 days unless you
  call it off.
- **Recently deleted** in Finance brings back a business or a property for 30 days.
- Shares with proof that the people named confirm, and roles that say who looks after something.
- The small *i* beside each choice says what it means, with an example.
- A new guide: [Businesses and properties](docs/businesses-and-properties.md).

### Changed

- A property one person owns is private now. One that was still waiting for approval is approved. Businesses registered earlier ask whoever
  runs them to choose.
- In a private book, its owner corrects and deletes alone. Requests about private money that were waiting for someone else are closed, and
  the owner is told.
- Pages of a business or property that don't fit in the bar, and actions you seldom need, are under **More**.
- Registering asks for the name first. The other details are optional.
- **Operations → Phone apps** says when a version is still waiting for its 32-bit or 64-bit file.

### Security

- Warnings about a name that is already taken, lines in money records and the log no longer give away that someone else's private business or
  property exists.

## [0.80.0] - 2027-01-01

### Added

**To update:** build the console again.

- When you publish a new version of a phone app in **Operations → Phone apps**, "What's new" can be filled in from a text file. Press the
  plus beside it and choose a `.txt` file of up to 3,000 characters. You can still change the words before publishing.

## [0.79.0] - 2027-01-01

### Added

- While someone's notices are off, Home offers **Turn on notices**, in the app and in the family web app. On an iPhone browser it leads to
  the steps for adding the app to the home screen, which notices need there.

### Changed

**To update:** update the server and run its database step, build the family web app, and publish the family and Circle apps again.

- Notices on the phone are on by default, also for accounts made earlier that never chose. Whoever switched them off keeps them off, the
  phone still asks each person first, and nothing is sent until your server is set up to send phone notices.
- The phone's own question comes up by itself on Home, without a card of ours in front of it.

### Fixed

- Switching phone notices on or off no longer switches notices by email off.

## [0.78.0] - 2027-01-01

### Added

**To update:** update the server and run its database step, build the console and the family web app, and publish the family and FamilyAI
apps again.

- FamilyAI's reminders can repeat: "remind me to take the bins out every Monday and Thursday until March". The card shows how it repeats
  before you agree, and you can change the days, how often and the last day there. Stopping one stops all the ones after it.
- Reminders in the calendar and the lists say how they repeat.

### Changed

- FamilyAI removes a reminder that was sent more than 90 days ago, because one that repeats leaves a line for each time.

## [0.77.0] - 2027-01-01

### Added

**To update:** update the server and run its database step, build the console and the family web app, and publish the family app again.

- A task can repeat on chosen days of the week, every few days, weeks, months or years, and until a last day or for good. Choose it while
  making the task, in the app or the console, instead of making the task first and setting its repeat afterwards.
- Events use the same choice in the app, with the days of the week and "every how many" that only the console had. The days also go along
  when an event is added to the phone's own calendar.

### Changed

- How a task or event repeats is said in full: "Every 2 weeks on Mon, Wed, until 3 Mar 2027".

## [0.76.1] - 2027-01-01

### Fixed

**To update:** publish the family and Circle apps again.

- A photo is no longer lost when Android closes the app while the camera is open. When the app starts again it says "Your photo was kept",
  and one tap takes it back to the chat, record or vault it was for. Only the person who took it is asked, for one hour, and signing out
  deletes it.

## [0.76.0] - 2027-01-01

### Added

**To update:** build the console and the family web app, and publish the family and Circle apps again. The Circle app has a new native part,
so build it again rather than updating only its code.

- See a file before you send it: in a chat, in Documents, on a record and in the Circle app. Each chosen file shows a small picture or its
  kind, its name and size, and opens in full with a tap.
- See a file after it is sent without leaving the app: photos with zoom, every page of a PDF, and text. Other kinds still open in another
  app. The console has the same **Preview** in Documents, on records and in Messages. In the family web app, a PDF opens in a new tab.
- In the Circle app, several files can be chosen at once. If one fails to send, trying again sends only the ones that are left.

## [0.75.0] - 2027-01-01

### Added

**To update:** update the server, build the console and the family web app, and publish the family app again.

- The Investments page starts with a summary: what is still invested and how it splits by kind, what it's worth now, what came back, what
  was gained, and the next date. Each currency stands on its own. In the app, choose between all the investments you may see and yours.

### Changed

- A clearer card for what the family holds: the total in funds with a bar that shows how it splits, then one line each for what is
  invested and what is owed. "Your position" has the same look, and says "All settled" when nothing is owed.

## [0.74.0] - 2027-01-01

### Changed

**To update:** build the console and the family web app, and publish the family app again.

- One eye for all money pages. Show the amounts once, and they stay shown while you move between Finance, a book, a debt, an investment,
  a business and a property. They hide again when you go to another part of the app, switch to another app or window, or lock it.
- Single amounts in a book's records, a record's history, rent, repairs, valuations and investments are hidden too until you press the
  eye, without the colour or sign that says whether money came in or went out.

## [0.73.0] - 2027-01-01

### Added

**To update:** build the console and the family web app, and publish the family app again.

- The top of every page inside another one says where you are, like **Finance › Family fund › Investments**. Press any part to go there.
- **Back** goes one step at a time. It closes what you opened last before it leaves the page, and the list is where you left it. The
  phone's own Back and the browser's Back do the same.

### Changed

- In the console, opening a business, an investment or a Circle person puts it in the address, so a reload or a shared link keeps it.

## [0.72.23] - 2027-01-01

### Changed

**To update:** update the server. If you use `deploy/backup.sh`, take the new one.

- Backups leave out the phone app files you publish. They took most of the room, and every new version made a new copy of all your
  files. After a restore, publish them again under **Operations → Phone apps**.

## [0.72.22] - 2027-01-01

### Fixed

**To update:** build the family web app, and publish the family app.

- A page opened straight from its address, such as one that opens a form at once, no longer comes up empty in the family web app.
- Date and time boxes no longer run off the side of a narrow browser window.

## [0.72.21] - 2027-01-01

### Fixed

**To update:** build the family web app, and publish the family app.

- Forms in the family app say what is missing under the box it belongs to, and again by the button. Before, it always showed under the
  last box, which could be a different one.

## [0.72.20] - 2027-01-01

### Fixed

**To update:** update the server.

- One notice that can't be delivered no longer stops the others that are due. It is tried again the next time.
- A notice waiting for later, because of quiet hours or a reminder set ahead, stays out of the inbox and the unread count until its
  time. Opening it early no longer stops it from coming.

## [0.72.19] - 2027-01-01

### Fixed

**To update:** update the server.

- When two records of one person are merged, their private debts, shared costs and diet notes go with them. Before, those stayed on the
  record that was put away. Whoever merges the two isn't told that there were any.

### Security

- Nobody can approve a merge of their own record, not from the console they hold either.

## [0.72.18] - 2027-01-01

### Fixed

**To update:** update the server and the console, build the family web app, and publish the family app.

- Businesses and properties: a registration always reaches someone who can review it, never the person who sent it. One sent back can
  be corrected and sent again. The console names a family member to own or run what it registers.
- The owner of a private property accepts its rent and repairs themselves.
- A contractor opens, starts and finishes their own job in the family app, seeing only that job and where it is.
- Whoever reports a repair hears what happened, and can answer **Not fixed**.
- When someone leaves a household or has died, their roles there end, the work they had goes back, and whoever organises the household
  hears of it. A death recorded by mistake puts them back.
- Finishing household work closes its task. If a task can't be made, someone is told.
- A task suggested for the family reaches the people who can publish it.

## [0.72.17] - 2027-01-01

### Fixed

**To update:** update the server and the console, build the family web app, and publish the family app.

- An approved payment now reaches the person who keeps the account it leaves. They get a notice, see it under **Payments to send**,
  and mark it sent, paid or failed on the phone. The phone, the web app and the console show the same buttons.
- Rent, deposits and repairs can go into an account someone else keeps. They count once that person says yes.
- A payment or claim that nobody else could approve is refused when you make it, and says so, instead of waiting for ever.

### Security

- One person, one voice: the console and its holder's own account can't approve each other's payments, claims, requests, loans
  or budgets, and can't reopen a month the other closed.
- A deposit can't be undone while paying it back is still waiting for the person who keeps the account.
- Only the owner of a personal book, or whoever looks after a child's money, can change or reverse its records. Someone given access
  can add to it.
- Money made by an investment is undone from the investment, so the two always agree.

## [0.72.16] - 2027-01-01

### Fixed

**To update:** update the server.

- Notices that ask someone to check or decide something now reach everyone who can, the console included: changes to people and the
  family tree, contacts, trusted roles, education support, welfare, reported messages and help getting back into an account.
- They no longer go to someone whose role has ended, to children, or to the same person under their other account.
- A message reported in a private chat stays there: the console is told only about chats it can already see.

## [0.72.15] - 2027-01-01

### Security

**To update:** update the server.

- Welfare: the console can change only the pages listed for it, such as categories, emergencies and volunteers. Everything else, and
  any page added later, it can only read. Before, a page was open to changes unless someone remembered to close it.
- The activity log says that an emergency had an update or a change of status, not the words that were written.

## [0.72.14] - 2027-01-01

### Security

**To update:** update the server.

- Files sent to the server's general file address are checked like those in Documents: the type must be allowed, the contents must
  match it, programs are refused, and the size limit holds. The apps don't use that address, but a signed-in person could reach it.

## [0.72.13] - 2027-01-01

### Security

**To update:** update the server, build the console and the family web app, and publish the family app again.

- An event with "Busy only" shows its details only to the people in it: who made it, its organisers and helpers, who is invited,
  and the owner of the personal calendar it is in. Anyone who could change the calendar, the console included, used to see everything.
- Whoever has to approve such an event can read it until they answer, and can only say yes or no. Then it is "Busy" to them too.
- Its papers stay with the same people. A paper added there and taken off later becomes its uploader's own.
- New lines in the activity log say "Private event", not what it is or where. Filters no longer give it away.
- A private event that is cancelled no longer takes up time for others. If everyone it belongs to has left the family, whoever runs
  the calendar can free the time, still without seeing what it was.

## [0.72.12] - 2027-01-01

### Security

**To update:** update the server.

- Showing a picture or a file no longer leaves its address in the activity log. The address could say whose private photo it was.
  Entries made before this update stay, as the log can't be changed.

## [0.72.11] - 2027-01-01

### Security

**To update:** update the server.

- When a member approves a private-access request about their money, the console sees only the books that member shared. Before,
  one approval opened every private book in the family.
- An approved task or property can now be looked at on its own page, never changed, and each look is written in the request's log.
  Before, the approval opened nothing.

## [0.72.10] - 2027-01-01

### Security

**To update:** build and publish the family app and Family Circle again.

- Android no longer copies the family app's or Family Circle's own data to a phone's Google backup. FamilyAI already refused. On a
  new phone you sign in again, as before.

## [0.72.9] - 2027-01-01

### Fixed

**To update:** build and publish the FamilyAI app again.

- FamilyAI no longer closes when its floating panel was put away just as the app locked or was unlinked.
  Not tried on a phone yet.

## [0.72.8] - 2027-01-01

### Fixed

**To update:** build and publish the family app and Family Circle again.

- The family app and Family Circle open on the page you were on, not on Home, if Android closed them while you were briefly away.
  Only the page's address is kept: encrypted on the phone, for 15 minutes, without any words you typed, and gone when you sign out.
  Not tried on a phone yet.

## [0.72.7] - 2027-01-01

### Fixed

**To update:** update the server, and build and publish the family app and Family Circle again.

- The family app and Family Circle no longer close when a notice arrives while the phone is open. Apps from 0.18.0 to 0.72.6 did,
  whenever a notice had separate words for the lock screen. Until a phone has the new app, the server sends it only the short words,
  so updating the server alone already stops it. Not tried on a phone yet.

## [0.72.6] - 2026-12-31

### Security

**To update:** build and publish the FamilyAI app again.

- FamilyAI: it starts listening only when you call it: its name, the buttons, its notification or a tap. A link from a web page or
  another app can still open it, and it then waits for a tap.
  Not tried on a phone yet.

## [0.72.5] - 2026-12-31

### Security

- A newer js-yaml in the console, the family app and Family Circle, closing a known problem that could keep it busy with a crafted
  file. It is only used by tools that build and check the apps.

## [0.72.4] - 2026-12-31

### Security

**To update:** run the database migrations, and build and publish the FamilyAI app again: some of the checks are on the phone.

- FamilyAI, Easy mode: once a chat has read words from outside, such as a text or a web page, later questions in it show their
  cards too. So do questions that look in such a chat. Chats from before this update count as having read some. A timer and other
  simple things still run by themselves.
- FamilyAI: while the family app is locked, or when another voice asks, private answers from earlier in the chat or from past chats
  are held back too, not only new look-ups. Background work and plans start only once unlocked.
  Chats from before this update count as private.
- FamilyAI: a memory can't be added or removed while the chat holds words written by other people, such as a text or a web page.
  Do it under Memory, or in a new chat.
- FamilyAI in other apps: a **Do it** counts only for what you were asked. If the screen changes meanwhile, such as to another
  chat, you are asked again.
- FamilyAI in other apps: buttons that can't be undone are also known in French, Spanish, Portuguese, German, Italian, Dutch,
  Swahili and Hausa. Reply, donate, tip and top up count too, and in a task that sends something so does a button without a name.
- FamilyAI: more kinds of one-time codes are kept from the AI: in groups ("123 456"), with letters, and "use 1234 to log in". The
  phone and the server both check. Update FamilyAI too, so they don't leave the phone.

## [0.72.3] - 2026-12-31

### Security

- The server uses newer versions of Django REST Framework (3.18), Pillow (13), cryptography (50 or 51) and webauthn (3), which
  close known security holes. One let someone who isn't signed in use up the server's memory. **To update:** install the
  backend's requirements again, or rebuild its image.
- Only JPEG, PNG, WebP and GIF pictures are ever read on the server, whatever a file is called. That keeps out made-up files
  aimed at the other kinds Pillow can read.
- The phone apps and the console use newer versions of `tar`, `ua-parser-js` and `minimatch`, with known problems fixed.

## [0.72.2] - 2026-12-28

### Security

- The three phone apps use `node-forge` 1.5.0. Older versions could accept a certificate that had been changed. It is part of
  Expo's build tools, not of what runs on your phone, so there is nothing new to install.

## [0.72.1] - 2026-12-28

### Added
- Family app: a slow shine on the **Next up** card, still when your phone asks for less movement.
- Family app: choose several people at once to watch a request or read a report.
### Changed
- Amounts have commas and two decimals everywhere, also while you type them.
- The middle priority of a task or repair is called **Medium**. Nothing stored changes.
- In a group, **@all** is for everyone. The older @everyone still works. Names stand out in colour once a message is sent.
- Each calendar says who can really see it: Family, Only me or Some people.
- A date more than a week away shows its month instead of the weekday.
- Console: the finance permissions page is laid out again, by fund, by person, approvers and children.
### Fixed
- An error in technical words is shown in plain ones, and a dropped connection says so.
- Analytics no longer shows internal codes such as "D09".
- Family app and Circle: links in the light theme are green, not brown.
- Console: photos on stories and the archive, and the drawer of calendar links, have their proper look.

## [0.72.0] - 2026-12-28

### Added
- Console: a group's rules in one place: who may send messages, use @everyone, add members and change its name and description.
- Console: take a task off whoever is doing it, without choosing someone else.
### Changed
- Console: anyone the group's rules allow may add members or change its name there, not only admins.

## [0.71.0] - 2026-12-28

### Added
- Console: a request to delete or correct money shows **before and after**, why, and who still has to answer.
- Console: **approve with conditions**. The person who asked marks each one as met, with proof.
- Console: review an emergency approval, and see who you are standing in for.
### Changed
- Console: the Approve buttons show only when the decision is yours to make.

## [0.70.0] - 2026-12-28

### Added
- Console: **Money history** across every book you can read, with search and filters by period, kind of book, book, account and direction.
- Console: a book's "started with" figures can use any two dates and chosen accounts.
- Console: a deleted book can be restored from the Finance page, and waiting requests show there too.
- Console: a link or notice about an investment opens that investment.

## [0.69.0] - 2026-12-28

### Added
- **Accounts held by a relative who doesn't use the app**, such as a grandparent with the cash box. One or more people record the money for them.
- When money leaves such an account, its other recorders and the approvers are told.
### Changed
- The console's Permissions page also shows who holds an account and who records it.

## [0.68.0] - 2026-12-28

### Added
- **Split a shared cost** between several people, in equal parts or exact amounts. Each part becomes a debt that its sharer agrees to.
- A sharer sees the total, their own part and who paid, and nothing about the others.

## [0.67.0] - 2026-12-28

### Added
- **Debts between people**: money one person lent another. Only those two can see it. The console, the family manager and FamilyAI can't.
- The other person agrees first, and it can be paid back in parts, changed, forgiven or marked as wrong.
- A debt with someone outside the family is private to whoever wrote it.
- Reminders 3 days before the date, on the day, and each week after.
- "Add to my book" records a debt as a loan in your own book.

## [0.66.0] - 2026-12-28

### Added
- **Family debt**: money a fund has borrowed, on a page of its own on the phone and in the console. It shows what was borrowed, repaid and is still owed, with the interest due today and the next payment.
- Record a new loan into one of the fund's accounts, or a debt the family already had. Pay it back monthly, by one date, or with no date.
- Reminders 7 days before a payment, on the day, and each week it is late.
- Letting a debt go, cancelling one recorded by mistake, and undoing the last repayment each need another adult's approval.
### Changed
- Interest on a loan the family borrowed that a payment didn't cover now stays owed. Before, it was dropped.

## [0.65.0] - 2026-12-28

### Added
- A business or a property can have **its own book** in Finance, with a **Money** section on its page: money in, money out and what is left, for any period.
- **Verified rent, tenants' deposits and finished repairs** can be put in that book, once each, when someone chooses to. A deposit is kept as money owed back, never as income. Paying it back can keep a part, with a reason.
- The money page groups books into **Funds, Businesses, Properties and Personal**, each with its own total. Money history can be filtered the same way on the phone.
- Rent can be recorded in the console with the day it was received.
### Changed
- Seeing a business no longer tells you which book it uses unless you can open that book.
- A book used by a business or property can't be deleted until it is taken off it.

## [0.64.0] - 2026-12-28

### Added
- A workflow step that may not be needed can be marked **Not needed**, so the workflow can still finish. An example is asking a fund for money when an event costs nothing.
- Steps that matter can't be left out, and neither can one whose request is waiting for a decision.

## [0.63.0] - 2026-12-28

### Added
- When you start a workflow on the phone, **choose who takes part**. They are told, can see it and can do its steps. Or start on your own.
- A workflow shows who is taking part.

## [0.62.2] - 2026-12-28

### Fixed
- The message box **grows as you type**, up to about six lines, then scrolls inside itself. The last message stays in sight. It works the same on the phone, in a browser and in the console.
- @names turn green while you type them on the phone too, as they already did in the console.

## [0.62.1] - 2026-12-28

### Fixed
- Task colours mean the same everywhere, on the phone and in the console: **gray** until accepted, **yellow** until finished, **red** when late, **green** when done.
- "For you" on Home says where a task stands ("Accepted, due tomorrow"), and one you finish stays there in green until the end of the day.

## [0.62.0] - 2026-12-28

### Added
- **Subtasks while creating a task**, each with its own person and date. They are made together with the task, or not at all if one is wrong.
- A task always shows its subtasks and how many are done, and a subtask says which task it belongs to. Lists say "2 of 3 subtasks done".

### Fixed
- Undoing a new task takes its subtasks and their notices away too.

## [0.61.0] - 2026-12-28

### Added
- A task can have a **description**, written when you create it and shown on its page, on the phone and in the console.

## [0.60.0] - 2026-12-28

### Added
- The vault opens with **the phone's own lock**: fingerprint, PIN, pattern or password, and face where the phone allows it for apps. Turn it on inside the vault. Your passphrase always works too.

### Fixed
- When the phone's lock doesn't open the vault, the app says why in plain words and what to do. A saved key that stopped working is forgotten instead of offered again.

### Security
- The key is made in the phone's secure hardware, can't be taken out, and works only after the lock is passed, each time. A phone that can't do that isn't offered it.

## [0.59.0] - 2026-12-28

### Added
- In `MONTHLY_COSTS`, a bill can name its plan and a monthly minimum: `Server (Pro)=20+, Domain=1`. The `+` means at least that much, and the total then says "from".

### Fixed
- One cost that can't be read or counted no longer spoils the rest: it keeps its row in Operations and says why.

## [0.58.0] - 2026-12-28

### Added
- The family app can open FamilyAI, or download it if it isn't on the phone: **FamilyAI → The app**.
- The download page it opens is for FamilyAI alone. Its link gives no other app, and works for 30 days.

## [0.57.0] - 2026-12-28

### Added
- **Two files for each phone app**: one for 64-bit phones and one for 32-bit phones. Each phone gets its own, and nobody is told until both are uploaded.
- Operations → Phone apps shows how much room the server has, measured live, and what the next update will need. A file that won't fit is refused before it is sent.
- **Older phone?** on the download pages gives the 32-bit file.

### Fixed
- An app file missing a part it needs to open, a test-only file, or one for computer emulators is refused with the reason.

Files already published stay out as the 64-bit ones. The next version of each app needs two files: [how to build them](docs/setup/app-updates.md).

## [0.56.0] - 2026-12-28

### Added
- **Notices in a browser**, switched on under Me in each one. They carry nothing: they only say "You have a new notice".
- New setting `WEB_PUSH_KEY`. Make one with `python manage.py generate_web_push_key`. Without it, notices can't be switched on. [How](docs/setup/web-app.md#notices-in-the-browser).
- They stop when someone signs out, the browser is removed or the web version is switched off. On a shared computer they move to whoever switched them on last.

## [0.55.0] - 2026-12-28

### Added
- In a browser you can add and save **documents and photos**, edit photos before sending, and record and play **voice notes**.
- Exports and the family's events as a calendar file save to Downloads.

### Security
- A saved copy leaves the page a minute after use. Only pictures, PDFs, sound, video and plain text open in a tab. Web pages and drawings are only ever saved, because they could run as part of the app.

## [0.54.0] - 2026-12-28

### Added
- In a browser, **money, votes, approvals and private access need your passkey each time**. It signs that exact request, so a changed amount or person is refused, and each answer works once. Adding what FamilyAI prepared counts too.
- Exports, private files, deleting, sharing and contact details need a passkey check from the last 5 minutes.
- The rules are on the server, and a new money or voting address is covered by itself.

The Android app is unchanged.

## [0.53.0] - 2026-12-28

### Added
- **The family app in a browser**, on phones, tablets and computers, for the people the console lets in. It is the same app, at a web address of its own. [How to set it up](docs/setup/web-app.md).
- On a wide screen, lists and records sit side by side. The family tree stands upright.
- On a phone it offers to add itself to the home screen, once per visit. "Not now" lasts 14 days.
- Me shows your passkeys, and can make new recovery codes.
- Someone who uses the web version gets a link to their notices in emails.
- `deploy/deploy.sh` builds and starts it when `FAMILY_WEB_ORIGIN` is set. Other hosts: any that serve plain files.

### Known limits
- The vault, app updates and working offline aren't on the web.
- Money, votes and approvals don't ask for the passkey again until 0.54.0. Don't let people in before then.
- Files and voice notes come in 0.55.0, and notices in 0.56.0.

## [0.52.0] - 2026-12-28

### Added
- The server and console are ready for the family app in a browser, for people the console chooses. **It is off for everyone** until the console switches it on in Security → Web version. The pages themselves come in the next version.
- Sign-in there is with a passkey only. The first time also needs a one-time code from the console, and a six-digit number read out to it.
- Every session is tied to its browser, locks after 10 minutes without use and ends after 12 hours. A shared computer gets 5 minutes and one hour.
- An optional daily limit for people who also have the Android app. There is none to begin with.
- Ten recovery codes, for someone who loses every passkey. The console must approve them again.
- New settings: `FAMILY_WEB_ORIGIN` (the https address people open) and `FAMILY_WEB_NAME`. The web version can't be switched on without the address.

### Changed
- ADR 0003 said family members have no web access. [ADR 0007](docs/adr/0007-family-app-on-the-web.md) changes that for chosen people. The vault stays off the web.

## [0.51.0] - 2026-12-28

### Added
- The server can back itself up every night, with settings only. The database and uploaded files go, encrypted, to any storage with an S3 address.
- Each copy is downloaded again and opened before it counts. The console looks in the storage and says if a copy is safe, late, failed or missing.
- `python manage.py offsite_backup --restore-test` loads the newest copy into a throwaway database, checks it and deletes it.
- New settings: `BACKUP_S3_ENDPOINT`, `BACKUP_S3_REGION`, `BACKUP_S3_BUCKET`, `BACKUP_S3_KEY_ID`, `BACKUP_S3_SECRET`, `BACKUP_PASSPHRASE`, `BACKUP_TIME`, `BACKUP_KEEP_DAYS` and `BACKUP_BY_WORKER`. All are optional.

### Changed
- `deploy/backup.sh` still works as before, and gives way when the server makes its own copies.
- The backend image now holds `gpg` and PostgreSQL 16's copying tools. Build with `POSTGRES_VERSION` for another version.

## [0.50.0] - 2026-12-28

### Added
- The Records tab opens on five short answers: background jobs, backups, problems, versions and equipment.
- Background jobs have plain names, how often they run, and which are late or never ran. Press one for its latest runs.

### Changed
- A job counts as a problem only while its newest run failed, or when it is late.
- Records of jobs that worked are kept 2 days, and failed ones 14. The newest success of each job always stays. The database stays smaller.
- The health list on the Records tab is gone, because Overview shows it.

## [0.49.0] - 2026-12-28

### Added
- Each service on the Operations page has its own Check now button, which spins, then shows a tick.
- The FamilyAI card asks its service whether it answers and takes the key, for any provider. It costs nothing.

### Changed
- A service's state follows its newest result: an email, notification or answer that works ends the warning.
- Every email counts, sign-in and reset codes included. An email service that refuses the server's address is named.
- The web server reports its own disk and settings, and the worker calls it from outside, so a server that is down shows.
- "Checked" shows the oldest result on the page, and only results that are out of date are checked again.
- Details are in plain words, with sizes in MB or GB.
- Reading kept text costs what newer Claude models charge, so FamilyAI's spending is no longer overcounted.

### Fixed
- A console that answers with an error no longer shows as working.

## [0.48.0] - 2026-12-28

### Added

- A wrong figure can be corrected: the amount, date, account or category of a record, an opening balance, or the amount, date,
  currency and account of an investment. Another adult approves, and sees the old and new figures side by side.
- Nothing is rewritten. The original entry is reversed on its own date and the right one is recorded, so the books read right on
  every day.
- Whoever keeps an account can ask to correct its records, even without managing the whole book.

### Changed

- A closed month, or later records that depend on the figure, stop a correction. The app says what to undo or reopen first.

## [0.47.0] - 2026-12-28

### Added

- An account, a book, an investment, a budget or a contribution plan recorded by mistake can be deleted. It needs a reason, another
  adult's approval, and the console's.
- What still matters stops a deletion first: money in the account, dues still owed, an investment still running. The app says what
  to settle.
- "Recently deleted" keeps it for 30 days. Whoever asked, or the console, can restore it exactly as it was. After that a record
  that was never used is erased; one with real entries stays hidden and its entries are kept.
- The names of accounts, budgets, contribution plans and investments can be changed without an approval.

### Security

- Nothing can be recorded in a book or an account while it is being deleted.
- Nobody approves their own request, and no stand-in can answer for a named approver.

## [0.46.0] - 2026-12-28

### Added

- When several people invest together, each can have their own part, as an amount or a percentage. "Split equally" fills it in, and
  the form says how much is still left to share out.
- The investment shows what each person put in, their percentage, and their part of the profit and of what comes back.

### Changed

- The parts must add up to the whole. Leaving them all blank still means equal shares.
- When a part changes, only the people whose part moved are told, without the amount in the notice.
- Rolling an investment over keeps everyone's share in proportion.

## [0.45.0] - 2026-12-28

### Added

- Treasury bills, bonds and fixed deposits work themselves out. Give the amount, the yearly rate and the term, and the maturity
  date, the interest and the amount you get back are filled in as you type. All of them can be changed to what the bank's paper says.
- A bond pays its interest every half-year unless you say otherwise, and shows each payment, the total and the gain or loss.
- A progress bar shows the day, the days left, what has been earned so far and the next interest payment.
- Roll-overs can be planned: the principal alone or with its interest, a number of times, until a date or until told otherwise. The
  money page reminds you at maturity; the books never change by themselves. Earlier and later investments are linked.
- Amount boxes on the finance forms show commas as you type.
- FamilyAI can record a bill, a bond or a deposit with its rate and term.

### Changed

- "Treasury bill or bond" is now two kinds.
- Interest is worked on the actual days over 365, in whole cents, and follows money added or taken out part-way.
- Gains are shown in green and losses in red.

### Fixed

- Investments in different currencies are no longer added together in the analysis.
- In the console's dark setting, the names in the investments list can be read. They were black on black.

## [0.44.0] - 2026-12-28

### Added

- The finance page shows two totals: the money in funds, and the money invested. They never overlap, and different currencies are
  listed, never added together.
- A book's figures add up: started with, plus money in, minus money out, is what is there now. Opening balances show as what you
  started with, not as income. Anything else is shown as "Other changes".
- Investments are in the money history, and can be listed on their own. Tapping one opens it.

## [0.43.0] - 2026-12-28

### Added

- A fund added from the console opens on its own page. While only the console can use it, the page says so and offers to give people
  access, starting with whoever holds the console. FamilyAI's card offers the same.
- The notice about a new fund says when your own account can't open it yet, and how to give it access.

## [0.42.0] - 2026-12-28

### Added

- Multi-accounts: one account whose money is kept in several places, such as cash, a bank and a payment app. Each place has its own
  balance, and the account shows the total. Its keeper arranges the places.
- An ordinary account can become a multi-account. What is in it becomes its first place, with its history unchanged.
- Paying from a multi-account asks which place the money comes from.

## [0.41.0] - 2026-12-28

### Added

- Each account in a fund has its own keeper: the person who really holds that money. Only they move it, and the fund shows who holds
  what.
- Money a manager or the console records in someone else's account waits for its keeper's yes. It is in no total until then.
- A keeper can hand an account over. The new keeper counts the money first, and a different amount is written down beside the books.
- A new kind of account, Other, for money kept somewhere else, such as an app.

### Changed

- A fund has managers, not one keeper. `migrate` makes today's keeper the keeper of every account in the fund and one of its managers.
  The second keeper can still see the fund.

## [0.40.0] - 2026-12-28

### Added

- Record a family event from a chat: write `@ai record this`, or use the button at the top of the chat. FamilyAI writes a draft from
  what was said, showing which message each fact came from.
- Anyone in the chat can suggest a change to the draft. The person who asked adds it to the Timeline, choosing who it is about and
  who can see it.
- A death, a divorce or anything as sensitive is never added from a chat. The draft stays, to be finished on the Timeline.

## [0.39.0] - 2026-12-28

### Added

- Write `@ai` and a question in a family chat, and FamilyAI answers there, for everyone in it.
- It can prepare a task, an event or a reminder from the chat. Only the person who asked sees the whole card and can confirm it.

### Security

- In a chat FamilyAI uses only what every person in that chat may see, checked again just before it answers.
- It isn't offered in chats with someone from Family Circle.

## [0.38.0] - 2026-12-28

### Added

- In Easy mode, FamilyAI sends a family message straight away, with Undo.
- In Easy mode it also places the call and presses Send or Save in the app it opened, if you allowed those permissions.
- FamilyAI can answer a message from its own notification, without opening the app, if you allowed it to read notifications.

### Changed

- Outside Easy mode nothing changes: you still press Send and Call yourself.

## [0.37.0] - 2026-12-28

### Added

- FamilyAI opens a place in the phone's own maps app, searches the web or YouTube, writes an email and saves a contact.
- When it has done a kind of task in another app before, the phone repeats the steps it knows without asking the model. Only button
  names are kept, on that phone.
- A setting for a cheaper model that does the easy steps in other apps. It works with any provider and is off until you set it.

## [0.36.0] - 2026-12-28

### Added

- When something is missing, such as when an event is, FamilyAI asks for it in one short question before it makes a card.
- If you don't know yet, say so: the card leaves it blank, with a "Fill in the rest" button. It can't be confirmed until it's filled in.

### Changed

- A task category FamilyAI can't match is left for you to pick, instead of stopping the card.

## [0.35.0] - 2026-12-28

### Added

- One FamilyAI card can add up to 20 of the same thing: people in a property or household, new family members, contacts, shopping
  items, or calendar events. One Confirm adds them all, or none.
- Each one can be corrected on the card, or left out.

### Changed

- Someone added to a property through FamilyAI is linked to them on the family list, when they are in the family.

## [0.34.0] - 2026-12-28

### Added

- FamilyAI finds people by nickname, by a name as it sounds, by either word order or part of it. If two people fit, it asks which one.
- It counts for you: how many, who hasn't, who has the most, and splits by person, status, branch or month.
- It knows whose birthday is next, by day and month only.
- When you correct a card it just made, the new card takes the old one's place, so nothing is done twice.
- `python manage.py assistant_question_bank` scores 60 questions on a made-up family, so you can see how well your own model answers.

### Changed

- When a list is long, FamilyAI says the real total and that it isn't showing everything.
- It chooses more carefully between a task, an event, a reminder and a family meeting, and gives a new task the category that fits.
- An event moved to another time keeps its length.

### Fixed

- "Today" and "overdue" follow the person's own time zone.

## [0.33.0] - 2026-12-28

### Added

- An Edit button on FamilyAI's cards: correct a name, a date, an amount or any other detail yourself, then confirm. In the family
  app, FamilyAI's app and the console.
- A plan's title and steps can be reworded before it starts.
- FamilyAI is told what you corrected, so it doesn't repeat the mistake.

### Fixed

- Undoing an event that FamilyAI added didn't work.

## [0.32.0] - 2026-12-28

### Added

- A FamilyAI plan can have up to 25 steps. Its spending limit and working time grow with them.

### Changed

- FamilyAI checks every step before it shows a plan. If something can't be done, it says what and why, and asks whether to do the rest.
- A plan stops at the first step that can't be done, so nothing is spent on the ones after it. A step with nothing to do is passed over.
- A card made by a plan waits 30 minutes instead of 10. The time it waits doesn't count against the plan.
- Signing out stops a plan that is running.

## [0.31.0] - 2026-12-28

### Added

- A question opened from a record says what it is about, with a way to ask about anything instead.

### Fixed

- "Ask about this" now works on funds, properties, households, businesses and contacts, which it silently left out of the answer.
- FamilyAI in the console says when something belongs to someone's own account, which it can't see, instead of guessing.

## [0.30.0] - 2026-12-28

### Added

- When FamilyAI changes something in the console, the page behind it loads again and shows it. If you are still typing there, it asks
  first, so nothing you wrote is lost.

## [0.29.0] - 2026-12-28

### Added

- The console's small FamilyAI chat lists your past chats.

### Changed

- It opens at its newest message, with the chat you last used on that page.
- It knows which page and record you are looking at, checked again by the server.

## [0.28.0] - 2026-12-28

### Changed

- FamilyAI has a card in More, with one page for everything: asking, what waits for you, briefings, reminders, memory, what it did,
  what it may do, and the linked apps. It is no longer a tab or in Me, so the bottom bar has five places.
- "Waiting for you" and "Your past questions" open by themselves instead of at the bottom of the Ask page.

## [0.27.0] - 2026-12-28

### Added

- The calendar also shows tasks that are due, your own reminders and the meetings you are invited to, in every view. Each kind has its
  own icon, colour and switch, on the phone and in the console.
- Tapping one opens the task, the reminder or the meeting.

### Changed

- The console's "Task deadlines" list is replaced by these.

## [0.26.0] - 2026-12-28

### Added

- A task can be for up to 12 people. Any one of them can do it, and it is then done for all. Each is told, reminded, and sees it under
  Mine. If one can't do it, it stays with the others.
- A task says who finished it.
- FamilyAI understands "a task for Ama or Kofi".

### Fixed

- When two people answered a task at the same moment, the second answer could overwrite the first. It is now checked against it.

## [0.25.0] - 2026-12-28

### Added

- A "Family" category for tasks.

### Changed

- The family's own tasks are for every member to see. Seeing one gives no right to change it. Their conversation and files stay with
  the people on them, and they don't fill up anyone else's calendar link.
- A family task made from another record, such as an emergency or a repair, still follows who may see that record. So do its subtasks
  and repeats.
- The "Financial" task category is now called "Finance", as everywhere else.

## [0.24.0] - 2026-12-28

### Added

- Call a meeting of the whole family from Meetings and votes, on the phone or in the console. Every active member is invited and can
  say whether they'll come.
- Change the time, place, link or agenda of a meeting that hasn't happened. People are told when the time or place changes, and not
  for a small change to the agenda.
- FamilyAI can call a meeting of the whole family.

### Changed

- The console, governance administrators and adults who hold an office can call a whole-family meeting. A council or committee keeps
  its own rules.

## [0.23.0] - 2026-12-28

### Added

- Meetings and votes in the family app: coming and past meetings with their agenda and minutes, elections, who holds each office, and
  the family's rules.
- Say whether you'll come to a meeting of a body you are in. Whoever runs it still records who was there.
- Put someone forward and vote in an election on the phone.
- Tutorials for answering a meeting and for elections.

### Changed

- A notice about a meeting, an election or an office opens it.

## [0.22.0] - 2026-12-28

### Added

- Relationships in the family app: the people and organisations the family knows, what is due next, a log of calls and visits, and
  follow-up reminders. Those shared with you are here too.
- Tutorials for logging a call or visit and setting a reminder.

### Changed

- A notice about a relationship opens it, not Contacts.

## [0.21.0] - 2026-12-28

### Added

- Services in the family app: the apps, providers and subscriptions the family uses, when each is due, and your requests. Suggest an
  app or a provider, ask for something, share a subscription, and review one you have used.
- Tutorials for suggesting an app and asking for something.

### Changed

- A notice about a subscription or a request opens Services.

## [0.20.1] - 2026-12-28

### Fixed

- Typing in the family app counts as use, so it no longer locks after 15 minutes of writing one long message. Family Circle
  already did this.

## [0.20.0] - 2026-12-28

### Added

- Family history in the family app: read and tell family stories, and look through the archive of pictures, letters and papers.
  Open it from More, Search or the quick actions.
- Up to 10 photos on a story or an archive item, with captions, on the phone and in the console.
- Tutorials for telling a story and finding a picture.
- The sample family has three stories and three archive items.

### Security

- A photo is shown only to people who can see the story or item it is on, checked every time it is opened. Its location and other
  hidden details are removed. Where downloads are off, others get only the small copy.

## [0.19.0] - 2026-12-28

### Added

- "Turn on notifications?" once, on Home, for each person on a phone, and only where the server sends them. The offer of a tour
  waits its turn.
- Me lists what the phone doesn't allow yet (notifications, reminders over other apps, installing updates), each with one tap to
  the right page of the phone's settings.

### Fixed

- Allowing notifications on a server that sends none no longer ends in an error: reminders still ring.

## [0.18.0] - 2026-12-28

### Added

- Phone notices say what kind of news it is ("You've been given a task"), and who sent a message. Never a title, a name in a
  record or an amount. Each person chooses more or less under Me, Notifications.
- A sound of its own for messages, tasks, the calendar, security, app updates and everything else, each with its own switch in
  the phone's settings, and FamilyOS's own small icon.
- A phone that is locked shows only the plain words, such as "Task update".

### Changed

- A notice opens the record it is about: a case, a meeting, a Circle request, a chat. If the connection is slow it tries again
  and then says so.
- No pop-up for the chat that is already on the screen.
- Where the server sends phone notices, they are on for a new account. The phone still asks before showing any.

## [0.17.0] - 2026-12-28

### Added

- A new design for every email, with the app's logo, a clear button and room for the code. Each still has a plain version. It
  works in dark mode and with pictures blocked, and has no tracking.
- A picture and a few words when a link to the console, an invitation, a password reset or the download page is sent in a chat.
  They never show a name or a code.

### Changed

- An email about a notification links to the console only for the person who runs it. Everyone else is told to open the app.

### Security

- An email address or subject with a line break in it can no longer add a header or another recipient.
- The console and the pages behind private links ask search engines not to list them.

## [0.16.0] - 2026-12-28

### Added

- An optional two-way link with Google Calendar. It is off, and no app shows it, until whoever runs the server sets up a
  Google client ([guide](docs/setup/google-calendar.md)). Each person then chooses for themselves.
  - Family events go to a calendar called "Family" in their Google account. It can't read their main calendar, email or profile.
  - A change made in Google comes back only where the person could make it in FamilyOS. Deleting in Google never deletes a
    family event.
  - Disconnecting ends the permission at Google and removes the stored key.

## [0.15.0] - 2026-12-28

### Added

- **Calendar on other apps:** a private link that shows your calendar in Google Calendar, Apple Calendar or another app. Choose
  full details or busy times only, and whether birthdays, your tasks and your reminders go with it. Stop or replace a link any
  time ([guide](docs/setup/calendar-links.md)).
- **Add to my phone's calendar** on an event.
- Guests invited by email get a calendar file. They get a new one when the event changes or is cancelled.

### Security

- The server's log and Caddy's log leave out the secret part of calendar links.

## [0.14.0] - 2026-12-28

### Added

- A **Birthdays** calendar for the family. It shows each living member's birthday every year, by day and month, never the year or
  the age. Only family members see it, and nobody can add to it or change it.
- Take your own birthday off it in **Me** (family app) or on your page in **Members** (console).

## [0.13.0] - 2026-12-28

### Added

- A reminder can ring like an alarm. It fills the phone's screen with **Stop**, **Snooze** and, when there is a place,
  **Directions**. It works without the internet and after a restart.
- **Ring at the time** on your own events and tasks. FamilyAI's reminders ring unless you ask for a quiet one.
- Settings for the alarm on each phone: on or off, its sound, and whether it may cover other apps.
- A guide to [what the phone apps ask for](docs/phone-permissions.md), and what happens if you refuse.

The family app and FamilyAI ask Android for exact alarms, full-screen notices, display over other apps, vibration and starting
with the phone. Signing out removes the coming alarms from the phone.

## [0.12.0] - 2026-12-28

### Added

- Events and tasks with a time remind you the day before, 2 hours before, 10 minutes before and at the time. Choose other times,
  up to five, or none. Something with only a date reminds you the day before and that morning.
- FamilyAI's reminders come at the same times. You can give it a place and other times when you ask.
- **Directions** on an event or a reminder with a place opens your phone's map app. The console opens OpenStreetMap.
- Each person's reminders, quiet hours and times said to FamilyAI follow the time zone their phone is in.

### Changed

- Quiet hours let through a reminder you set yourself, 10 minutes before and at its time. Others wait. One that would be too late
  by then goes in the list without a sound.
- Reminders are checked every minute instead of every five.
- A day's task reminders come from 7 in the morning in the family's time zone, not just after midnight.

Events made before this version had no reminder unless someone chose one. They now have the usual times.

## [0.11.0] - 2026-12-28

### Added

- Web addresses in a family chat are links. A long one is shown short, with the site's name always in full. An address made to
  look like another site is shown whole, and isn't a link.

### Changed

- The link for downloading the apps is short enough to read in a message: `https://your-server/get/...`. It still can't be
  guessed and still ends after 30 days. Links already sent keep working.

### Security

- The server's logs no longer hold the secret part of a download link.

## [0.10.0] - 2026-12-28

### Changed

- The notes about a new version of an app can be 3,000 characters long instead of 500. On the phone they scroll, with Update and
  Later always in view. The notification shows the start.

## [0.9.0] - 2026-12-28

### Added

- A phone the app was put back on is recognised. The console shows "Same phone, reinstalled" beside it, and approving it removes
  the old entry in the same step.

It is only a hint. It points at the same person's own approved phone, and nothing changes until the new phone is approved by hand.

## [0.8.0] - 2026-12-28

### Changed

- The family app and Family Circle lock after 15 minutes without use, instead of an hour. Touching the screen or typing counts as
  use. Reading a screen that refreshes by itself doesn't.
- An open screen locks on time, instead of at the next request.

For server owners: `SESSION_IDLE_TIMEOUT_SECONDS` is now 900 when it isn't set. If your own settings file says 3600, the hour
stays until you change it.

## [0.7.0] - 2026-12-28

### Added

- Sign in and unlock with the phone's own lock (fingerprint, face, PIN, pattern or password), in the family app and Family Circle.
  It is offered once after a password sign-in and can be switched on or off in Me, or Security in Family Circle.
- The console shows which phones use it.

### Security

- The key is made in the phone's secure hardware and never leaves it. The server checks a new signature each time.
- Two-step sign-in is still asked for. Changing or resetting a password, removing a phone or ending its session switches the
  phone's lock off, and the password is asked for again every 30 days.

## [0.6.0] - 2026-12-28

### Added

- Add several people at once: to a chat, an event, a task, a household, a business, a role, a shared contact and more. Those
  already there are greyed out. If one can't be added, the others are, and only that one stays chosen for another try.
- The phone app can add the people who live in a household.

### Changed

- Someone living in a property can be linked to their family record, instead of a typed name. The server refuses a person from
  outside the family, and the same person twice in one place.

## [0.5.0] - 2026-12-28

### Added

- Saved messages have their own list, on the Messages page of the family app and the console. Opening one goes to it in its chat.
  Only you see what you saved.

## [0.4.0] - 2026-12-28

### Added

- Remove a wrong family link: whoever added it can, in the family app or the console, until someone verifies it. After that a
  verifier removes it in the console. Both people stay, and a reason is kept.

## [0.3.0] - 2026-12-28

### Added

- A digital clock for every time box, in the console, the family app and FamilyAI: type the time, or choose the hour, the
  minutes, and AM or PM. The daily briefing can come at any minute.

## [0.2.0] - 2026-12-28

### Added

- An eye on every password box, to show what was typed: in the three phone apps, and on the console's reset and unlock pages.
  It covers the vault's passphrase too.

## [0.1.13] - 2026-12-28

### Fixed

- A record id that isn't valid gets a clear answer instead of a server error.

## [0.1.12] - 2026-12-28

### Fixed

- The Welcome page after a first sign-in opens Home after one save, in the family app and Family Circle.

## [0.1.11] - 2026-12-28

### Fixed

- Two people acting on the same approval at once no longer clash. The second is told it is already decided or withdrawn, and a
  withdrawn vote can't open again.

## [0.1.10] - 2026-12-28

### Added

- A page of its own for a wrong or old link in the phone apps, with a way back to Home.

## [0.1.9] - 2026-12-28

### Security

- The console tells the browser to run only its own scripts, with a new one-time value for each page, so anything slipped into
  a page isn't run. It can't be shown inside another site, and links don't tell other sites where they came from.

## [0.1.8] - 2026-12-28

### Changed

- FamilyAI is completely off while the phone is locked or its screen is off: it doesn't listen, read aloud, or open. It
  listens again once the phone is unlocked.

### Fixed

- The wake word page shows that it is off after signing out of the family app.

## [0.1.7] - 2026-12-28

### Fixed

- FamilyAI no longer says "You don't have access to this" for a moment when it opens. It links again and asks once more.
- Opening the family app no longer cuts FamilyAI off for a moment.

## [0.1.6] - 2026-12-28

### Fixed

- The console's month calendar shows what is on the days before and after the month. Before, those days looked empty.

## [0.1.5] - 2026-12-28

### Fixed

- A phone's "last used" follows its use, to within five minutes. Before, it showed the last sign-in.

## [0.1.4] - 2026-12-28

### Fixed

- A page opened a second time in the phone apps no longer shows what it showed before.
- More screens in the family app load again when you come back to them, such as Activity, Me, Boards and reports.

## [0.1.3] - 2026-12-28

### Fixed

- A very long name no longer stops an event, a notice or an activity entry from being saved. Its title is cut to fit.

## [0.1.2] - 2026-12-28

### Fixed

- Daily jobs, such as reminders and tidying up, run at set times. Before, each restart of the server put them off, so with
  frequent restarts they might never run.

### Added

- `HOME_TIME_ZONE`: the time zone those times are in ([guide](docs/setup/region.md)). UTC if not set.

## [0.1.1] - 2026-12-26

### Security

- Updated the npm packages with known security problems in the console and the three phone apps. The apps stay on
  Expo 52; see [apps/patches](apps/patches/README.md).

## [0.1.0] - 2026-12-25

The first public version.

### Added

- The server, the management console, and three Android apps: the family app, Family Circle and FamilyAI.
- A first-run page that creates your family on a new server.
- A choice of hosting, email provider, country, currency and AI provider, including a model on your own machine.
- Phone app updates from your own server.

### Known limits

- No independent security audit yet ([SECURITY.md](SECURITY.md)).
- The "FamilyAI" wake word has been tested only with computer voices, not on a phone.
- Android and English only.
