# Money

FamilyOS keeps the family's books. **It is a ledger: it never moves real money.** Someone sends the money outside the app and
records it here.

Every entry is double: what leaves one place arrives in another. Posted entries are never edited or removed. A mistake is
reversed, and the reversal stays in the history.

> **Before you update a server that already has money in it, back up the database** ([how](backup-recovery.md)). Several updates
> change how money is stored. Each is tested on a database with data in it, but a backup is the only way back.

## Books, and who may do what

A book is a set of accounts: a family fund, a welfare fund, the money of a business or property, or one person's own money. The money
page groups them: Funds, Businesses, Properties and Personal, each with its own total.

| Who | What they may do |
|---|---|
| **Manager** | Runs the book: accounts, budgets, plans, requests. Sees everything in it |
| **Approver** | Says yes or no to payments and to changes. Nobody approves their own request |
| **Keeper** | Holds the money of one account, such as the person with the bank card. Records what goes in and out of it |
| **Viewer** | Sees the book |

A personal book is its owner's. Under-18s don't see amounts in family funds unless a parent, their guardian or the family manager
allows it.

### Keepers

Every account of a fund has one keeper: the person who really holds that money. Only they move it. What a manager or the
console records in someone else's account waits for its keeper's yes, and counts in no total until then.

**While nobody keeps an account, no money leaves it**: not through an approver, a manager or the console. Choose its keeper first. Undoing a
wrong record is not spending, so it still works.

### Expense claims

1. Someone claims money they spent: the fund, the kind of expense, the amount and the receipt.
2. An approver says yes, in part or in full, or no. Nobody approves their own claim.
3. Every keeper of the fund hears that it is ready. The first to release it picks one of their own accounts, and the money leaves it then.

A keeper can release a claim of their own once someone else has approved it. The record says it was paid to themselves.

### Money held by a relative who doesn't use the app

An account can be held by a relative instead, such as a grandparent with the cash box. One or more people record it for them.

- Any one recorder does what a keeper does: records money in and out, and confirms what others recorded.
- When money leaves the account, the other recorders and the approvers are told.
- A recorder can't approve and pay their own request.
- The holder must be a living adult of the family. The console or a family finance administrator changes the holder and recorders,
  and must say why. A living relative who starts using the app can be made its keeper.

### Handing over

A keeper can hand an account over. The new keeper counts the money first, and a different amount is written down beside the books.

### Accounts in several places

When one account's money is kept in several places, such as cash, a bank and a payment app, make it a **multi-account**. Each
place has its own balance, the account shows the total, and its keeper arranges the places. An ordinary account can become one: what
is in it becomes the first place, with its history unchanged.

### Funds added in the console

A new fund opens on its own page. While only the console can use it, the page says so and offers to give people access.

## Totals that add up

For any period and each currency: **started with + money in − money out = what is there now**. If something else changed the
balance, such as an exchange difference, it has a line of its own.

The money page shows two totals that never overlap: money in funds, and money invested. Money [in deals](deals.md), and money held for the
partners of a deal, have lines of their own. Different currencies are listed next to each
other, never added together.

## Businesses and properties

A business or a property can have a book of its own, or **share one**. Someone who manages it creates the book, or picks one they already
manage. Its page then has a **Money** section: money in, money out and what is left, for any period.

### Which place is it for?

When a book is used by a business or a property, the form for money in, money out, a payment, a claim or a regular payment asks **Which
place is it for?**

- Choose one place and all of it counts there. **Split it** gives each place its own amount. Choosing none is fine too.
- A flat or a shop inside a property can be chosen as well. It counts once in the property.
- The money itself is in the book once. A place only shows what was marked as its own, so two places can share a book without mixing their
  figures.
- What was marked follows the money: a claim that is paid back, a regular payment, or a payment that arrives in parts.
- Change it later from the record's own page, unless its month is closed or it was checked against a statement.
- Rent, repairs and deposits are marked for their property by themselves.
- A private place uses its own book or its owner's personal book, and a family place never uses someone's personal book.

### Bank and mobile money charges

When money leaves a bank or mobile money account, the form shows the charge and the total that leaves. It is worked out from a list your
family keeps, and it is only a suggestion: change it, remove it or add one.

**Setting the list up.** It starts empty. In the console open **Finance → Banks and mobile money** and add each bank or network with what it
takes: a fixed amount, a percentage, or steps such as "up to 100: nothing; up to 1,000: 0.5%; above: 5". You can set a lowest and a highest
charge, and different charges for each kind of payment (same bank, another bank, cash out). The console and finance administrators change the
family's list. Whoever manages a book, or keeps its accounts, can add one for that book alone.

**What it does to the figures.** The charge is its own cost under "Bank and mobile money charges", joined to the payment. A debt of 100 paid
with a charge of 1 is 100 paid, and 101 leaves the account. Undo or correct the payment and its charge goes with it. Cash and investment
accounts have none.

Charges are worked out only for accounts in the server's own currency. In another currency, type the charge.

### When you can't open the book

Running a shop doesn't give you its book. Use **Send to be recorded** instead: money in or out, the amount, the date and what it was
for.

| Who | What they can do |
|---|---|
| The person who sends it | Sees only what they sent, and takes it back while it waits. Never the book, its accounts or its balance |
| Whoever keeps an account, or manages the book | Records it in an account they choose, or says why not |
| The console | Sends for a family place. It answers only when no family member can |

- Nobody records what they sent themselves, unless they keep that account alone. Two accounts of one person count as one person.
- A reminder goes out after three days. If nobody could answer, it is refused at once, so nothing is left waiting for no one.
- Deleting the business or property closes what was still waiting and tells the person who sent it.

A business or property without a book shows **Set up its book**: one step makes the book and its first account.

### Disputing a decision

One approver's yes or no is enough. Another approver who thinks it was wrong can dispute it within 30 days, with a reason. It can't be someone who
asked for the money or is paid by it, and a personal book has no disputes.

- The console keeps the decision or changes it. This is the one time the console can approve money.
- If the person behind the console asked, decided, is paid or disputes, the family votes instead. Every adult who votes reads the amount, the
  fund, what it is for and the reason, unless the fund is restricted: then they read only who decided and who disagrees.
- An approved payment waits while it is disputed. Money already sent is put right by hand.
- A changed decision is final.

### Who hears about money

| Who | What they hear when money is recorded, corrected or undone |
|---|---|
| Keepers, managers and approvers of the fund | Who did it, how much, what for and which account |
| Every other member of the fund | Only that something was recorded |
| Anyone under 18 | Only that something was recorded, whatever their part in it |
| Anyone, about a personal book | Nothing |

Managers also hear when something waits for an approver, and who decides it.

### Who can open a book

Whoever manages a book sees **Who can open this book** on its page. They can let someone look, let someone manage it, or take it away again.

### What the console sees

The console sees and records in the books of **family** businesses and properties. It never keeps an account there, and approves a
payment only when it answers a dispute. It sees nothing of a book that a private place uses, or one whose business hasn't chosen private or
family yet.

### What goes in

| Money | In the book |
|---|---|
| Rent someone has verified | Rental income |
| A tenant's deposit | Money you owe back. It is never counted as income |
| A deposit paid back | Clears what was held. Any part you keep becomes income, with the reason |
| A finished repair | Property and maintenance |

- **Nothing is recorded by itself.** Each item says "Not in Finance yet" until someone puts it there, once.
- Seeing a property doesn't show you its money, and seeing the book doesn't open the property.
- A property owned by a business uses that business's book until it has its own.
- A book can't be changed or removed while it holds a tenant's deposit.

## Money the family owes

**Family debt** is money a fund has borrowed. It has a page of its own, with the total still owed in each currency.

| You choose | Options |
|---|---|
| **Who lent it** | Someone in the family, or any name |
| **Where it went** | Into one of the fund's accounts, or it is a debt the family already had |
| **How it's paid back** | Monthly payments, one date, or no date |

- Pay it back in parts. Interest is simple, by the day, and is taken first. Unpaid interest stays owed and never earns interest.
- The lender can't record a repayment to themselves.
- Reminders come 7 days before a payment, on the day, and each week it is late.
- Letting a debt go, cancelling one recorded by mistake, and undoing the last repayment each need **another adult's yes**.
- Borrowed money isn't income, and the debt is shown apart from the funds.

## Debts between people

Money one person lent another, such as a bus fare. **Only the two people on a debt can see it, or that it exists.** That includes
the console, the family manager and FamilyAI. A locked phone shows only "A debt needs your answer".

- The other person is asked to agree. The debt counts once they do. A no needs a reason.
- Pay back in parts. When the person who owes records a payment, the lender confirms it.
- The lender can forgive all or part of it. Changing an agreed debt needs the other person's yes.
- Either can say something is wrong. It stays marked until both close it.
- A debt with someone outside the family is private to whoever wrote it, and nobody is told.
- **Add to my book** records it as a loan in your own book. It is never income, and never automatic.

### Split a shared cost

Who paid, the total, and who shares it: in equal parts, or exact amounts that must add up. In equal parts, any cents left over are
the payer's. Each part becomes a debt of its own that its sharer agrees to. A sharer sees the total, their own part and who paid,
never the others' parts or answers.

Debts are for family members aged 18 and over. Nothing about these debts is written in the activity log.

## Investments

| Kind | What you give | What is worked out |
|---|---|---|
| Treasury bill, fixed deposit | Principal, yearly rate, how many days | Maturity date, interest, amount back |
| Bond | Face value, price paid, coupon rate, maturity date | Every payment and its date, total interest, gain or loss |
| Shares, digital assets, land, a business, anything else | What was put in, and what you expect | Gains and losses as you record them |

- Interest is counted on the actual days over a 365-day year, in whole cents. **Your bank's paper wins:** type its figure over
  the one worked out, and that is kept.
- The lengths offered for a bill are only suggestions. Any number of days works.
- A **roll-over plan** says what should happen at maturity. FamilyOS reminds you on the day. It never records the new investment by
  itself, because the rate has usually changed.
- When several people invest together, each has a **part**, as an amount or a percentage. The parts must add up to the whole.

The top of the Investments page adds up the investments listed under it: what is still invested and how it splits by kind, what that is
worth now, what came back, what was gained, and the next date. Each currency stands on its own.

These figures are for your records. They aren't advice about what to invest in.

## Delete and correct

| | Delete | Correct |
|---|---|---|
| **For** | An account, book, investment, budget or plan that shouldn't exist | A wrong amount, date, account or category |
| **Who agrees** | The console and another adult | Another adult |
| **What happens** | It is hidden, and can be restored for 30 days | The entry is reversed on its own date and the right one is recorded |
| **Afterwards** | Never used: erased. Has real entries: stays hidden, entries kept | Both entries stay in the history |

The app refuses while something still depends on the record, such as money left in an account or a month that is closed, and says
what to do first. In a private book the approver sees only the name and the reason, or for a correction that one record's old and new figures.

A request that nobody answers ends after 14 days.

## Currency

Each book has a main currency, and each account its own. A new book starts with the server's currency
([region.md](setup/region.md)).
