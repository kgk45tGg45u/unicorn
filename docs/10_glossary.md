# 10. Glossary

Words used in the app, the documents and the code. Code names are in `code font`.

| Word | Meaning | In the code |
|---|---|---|
| **UNIQ** | Unicorn's unit of account: one approved hour of work = 1 UNIQ before tax. Not money: it cannot be exchanged, transferred or sold. | `ledger`, amounts in UNIQ |
| **Fund 2** | The fund that pays members for hours worked and pays transfers. | `Account.kind = fund2` |
| **Fund 1** | The fund that receives every UNIQ spent. Its balance is cancelled at each period close. | `Account.kind = fund1` |
| **UNIQ outstanding / Fund 1's deficit** | UNIQ paid out but not yet spent: members' and former members' savings. | `−balance(fund2)` |
| **Period** | A calendar month (Europe/Berlin). | `ledger.Period` |
| **Flat tax** | One share of every paid hour, the same for everyone, that pays for everything except members' own purchases. | `Period.tax_rate` |
| **Tax balance** | The monthly rule that sets the next month's flat tax so that what members can buy equals what is made (book p. 88). | `macro.services.next_tax_rate` |
| **Transfer** | UNIQ paid without work, by the plan's decision: the equal pension, care. Covered by the tax. | `Transaction.kind = transfer` |
| **Retirement account** | A member's own locked savings in UNIQ. | `Account.kind = retirement` |
| **Former member** | Someone who left. They keep their UNIQ and can spend them, but earn none. | `Member.status = former` |
| **Unit** | A group or one person that makes products or performs services. | `units.Unit` |
| **People wanted** | A unit's search for people to work with. It informs; the unit decides who joins. | `units.PeopleWanted` |
| **Working council** | All workers of a unit with two or more workers (unless its rules choose a smaller council). It approves the unit's hours and decides its production. | `units` council tables |
| **Responsible** | The council member who, for a period, keeps the unit's profile and speaks for it. Rotates. | `units.Responsibility` |
| **Council rules / internal contract** | The unit's own rules, signed by its workers. | `units.CouncilRules` |
| **Union** | A group of related working councils. Advises; never commands. | `bodies.Union` |
| **Local council** | Members living in one area, for local matters. | `bodies.LocalCouncil` |
| **Item** | A kind of product or service, with a unit of measure. | `catalogue.Item` |
| **Placeholder** | An item nobody in Unicorn makes yet. | `Item.status = placeholder` |
| **Offer** | One unit's way of making an item: recipe, cycle, price. One row of the input-output table. | `catalogue.Offer` |
| **Recipe** | An offer's inputs, tools and working time. | `OfferInput`, `OfferTool` |
| **Input source** | Where an input comes from: `unicorn`, `own_free` ("I provide it free"), `buy_outside` ("buy it from capitalism"). | `OfferInput.source` |
| **Rhythm** | How often a new input is needed: every time, when the last one is finished, once a month or once a year. | `OfferInput.rhythm`, `lasts_for` |
| **Thing in use** | An input that serves many jobs, sessions or batches of a unit until it is finished or its month or year is over. | `market.RunningSupply` |
| **Labour value / price** | The hours inside one unit of an item, direct and indirect. The only price in UNIQ. | `Offer.value_total` |
| **Direct / indirect hours** | Hours worked on the item itself / hours inside its inputs and tools. | `value_direct`, `value_indirect` |
| **Euro content** | The euros of bought inputs and tools inside one unit of an item. Shown, never charged in UNIQ. | `Offer.euro_content` |
| **Advance share** | The share of expected orders a unit may make ahead of orders (default 10%). | `Offer.advance_share` |
| **Own-initiative products** | Products made beyond orders and the advance share. Paid only when sold. | `HoursEntry.status = pending_sale` |
| **Written off** | Products that expired or stayed unsold. Their hours are waste, taken back by the tax. | `StockLot.status = written_off` |
| **Hold** | UNIQ reserved for an order or booking until delivery. | `ledger.Hold` |
| **Needs board** | The page that shows what members need and Unicorn lacks. | `market` needs views |
| **Ticket** | Any request, proposal, complaint, flag or decision, with its history. | `tickets.Ticket` |
| **Brief** | The short text deciders read before deciding. | `Ticket.brief` |
| **Check question** | One question about the brief that confirmers must answer correctly before voting. | `Ticket.check_question` |
| **Random confirmers** | Four members drawn at random who must all say yes for a ticket to pass. | `tickets.Confirmation` |
| **Panel** | Twelve members drawn at random after a "no"; 7 yes approve. | `Confirmation.round = panel` |
| **Petition** | Signatures that force a referendum. | `votes.Petition` |
| **Referendum** | A vote of all members. | `votes.Referendum` |
| **Mandate** | Power given to one delegate for one decision only. | `tasks.Mandate` |
| **Task** | A piece of work from a ticket that anyone can take. | `tasks.Task` |
| **Plan check** | The automatic check of a request against the plan: green, amber, red. Never a refusal. | `plan.services.check` |
| **Yearly plan** | Shares, budgets, investments, focus and closures for a plan period. | `plan.PlanPeriod`, `PlanVariant` |
| **Planning group** | Randomly drawn members (with union advisers) who draft 2–3 whole plans. | `plan.PlanningGroup` |
| **Trade fund** | The euros members hold for the group in their own bank accounts. | `tradefund` |
| **Holder** | A member who holds part of the trade fund. | `tradefund.Holder` |
| **Cap** | The most a holder may hold. | `Holder.cap` |
| **Trust rating** | A score from the fund's records that sets a holder's cap. Nothing else. | `tradefund.trust` |
| **Payment request** | "Please pay €X to Y with reference Z", confirmed by payer and receiver. | `tradefund.PaymentRequest` |
| **Purchase request** | A request to buy something from capitalism with fund euros. | `tradefund.PurchaseRequest` |
| **Set-aside** | The part of an outside sale held for the group. | `FundEntry.kind = setaside` |
| **Loss reserve** | A slice of every set-aside that covers thefts and missed payments. | `FundEntry.kind = reserve` |
| **Planning rate** | Euros earned per hour of outside sales. Used only to compare making with buying. Never an exchange rate for UNIQ. | `macro` planning rate |
| **Warning lights** | Signals of hidden inflation and euro trouble: unspent UNIQ, shelves, unsold, street price, euro reserve, idle shifts. | `macro.MacroSnapshot.lights` |
| **Are we on track?** | The page that compares the real world with the simulation's conditions for success. | `macro` world tracker |
| **Hard frame** | The rules HF-1 to HF-20 that the code enforces. | `rules.hard_frame` |
| **Default** | Any rule outside the hard frame, changeable at its tier. | `rules.Parameter` |
| **Tier** | Who may change a default: `unit`, `confirm`, `plan`, `referendum`, `hard`. | `Parameter.tier` |
| **Post box** | The registered association (e.V.): no money, no decision power, signs where the law needs a name. | (legal) |
| **Coordination unit** | The system unit whose hours are governance work. | `Unit.kind = coordination` |
| **Identity helper** | A verified member who checks new members in person. | `members.InPersonCheck` |

## The words on the pages

*Owner, 2026-12-25: the pages use only everyday words. The words above stay in the rules (docs/01), the documents and the code. When a page needs a word that is missing here, choose the plainest one and add it to this table.*

| Book, documents, code | On the pages | How a page explains it where it first matters |
|---|---|---|
| UNIQ | UNIQ | One hour of work gives 1 UNIQ, the same for everyone. |
| unit | workplace | One person or a group that works for others. For a person's own: "my workplace", or simply "my work". |
| social unit | workplace that is free for everyone | Nobody pays for the help; everyone pays the hours together, through the tax. |
| people wanted | looking for people | "2 people wanted, about 10 hours a week." |
| working council | colleagues | "Your colleagues decide", "Our decisions", "Our rules". |
| responsible | contact person | The one who speaks for the workplace for now. |
| offer | offer | What a workplace does or makes for others. |
| recipe | what it needs | The things and tools the work uses. |
| input | needed thing | |
| made in Unicorn | another workplace makes it | |
| own, free (`own_free`) | I have it | Provided free by a member. |
| rhythm: lasting, month, year | one lasts for several · once a month · once a year | "One lasts for about 20 jobs." |
| thing in use | thing in use | It serves several jobs, until it is finished. |
| bought outside, bought from capitalism | bought in a shop | Paid with the shared euros, never with UNIQ. |
| direct hours, indirect hours | direct work, indirect work | Direct work is done on the thing itself. Indirect work is inside the things it needs. |
| euro content | bought in shops | |
| batch | one go | How many are made at once. |
| cycle days | days until it is ready | |
| advance share, made ahead | made ahead, without an order | |
| own initiative | made without an order, paid when sold | |
| placeholder | nobody in Unicorn makes it yet | |
| hold, held UNIQ | set aside | Set aside until the work is done, then used. |
| needs board | wanted | What people are looking for. |
| flat tax | tax | The same share of every hour, for care, tools and people who cannot work. |
| Fund 1, Fund 2 | (only in the open books) | "The UNIQ are used up when you spend them. Nobody else gets them." |
| period | month | |
| ticket | topic | A question, an idea, a proposal or a complaint. |
| random confirmers | members chosen at random | "4 members chosen at random". |
| panel | 12 members chosen at random | |
| seat | you were chosen | "You were chosen to look at this." |
| brief | in short | |
| referendum | vote of all members | |
| petition | petition | Signatures that ask for a vote of all members. |
| mandate, delegate | the person chosen to do it | |
| mediation | help with a disagreement | Three members help both sides to agree. |
| mediator | helper for disagreements | |
| flag | report | |
| trade fund | shared euros | Euros that belong to all members together. |
| holder | euro keeper | A member who keeps a part of the shared euros in their own bank account. |
| cap | the most you may keep | |
| trust rating | how much you may keep, and why | |
| payment request | please pay | |
| purchase request | something to buy | |
| set-aside | the part for everyone | |
| union | union of workplaces | Workplaces of the same trade that help each other. |
| plan check | check against the yearly plan | |
| default | rule that members can change | |
| hard frame | basic rules | |
| input-output table | how everything is made | |
| verified member | member (after someone checked who they are) | |
| vouch | confirm that you know someone | |
| identity helper | member who checks IDs | |
| in-person check | meeting in person | |
| coordination work | deciding together | Hours for votes, checks and meetings. |
| **Added when all other pages were rewritten (P15.T35):** | | |
| applicant | new, not confirmed yet | |
| trial (the first months of a unit) | new | |
| dormant | quiet for a long time | "Nothing has happened here for a long time." |
| slot, session | date | |
| standing order | comes again and again | "every week", "every month" |
| courier | a member brings it | |
| carrier | parcel service | |
| outside customer | somebody outside Unicorn | |
| tax reserve | the part for my taxes | |
| loss reserve | kept for losses | |
| benefit claim | help with my bills | |
| guarantee claim | I had too little for what I need | "How much was missing?" |
| trust score | points | They only say how many shared euros a euro keeper may keep. |
| contest | this is not right, look at it again | |
| annulled | taken back | |
| recognition | thank you | |
| join forces | work together with others | |
| check question | small question | Shows that somebody has read the text before they decide. |
| quorum, turnout | how many have to vote, how many have voted | |
| abstain | I do not mind | |
| position, agreement (in a mediation) | my side of the story, solution | |
| warning lights | signs | good, look at it, not good, not measured yet |
| default world (of the simulation) | on the computer | "On the computer it was 82.82 euros." |
| planning group | the members who write the plan | |
| plan variant | one of the plans | |
| focus, investment, closure (in a plan) | do more of something, buy or build something, what stops | |
| forecast | what would happen then | |
| expert adviser | member who gives advice | |
| union delegate | speaks for a workplace | |
| local council | local group | |
| consumers' council | group of customers | |
| guideline (of a consumers' council) | wish | |
| trade standard | how to do something well | |
| trade code | kind of work | One short word that others use for it too. |
| retirement account | saved for later | |
| capitalist job | job outside Unicorn | |
| assist, acting for | do things for somebody else | |
| portfolio | what I can do | |
| passkey | log in with my face or finger | Said once: "This is also called a passkey", because phones say so. |
| recovery codes | emergency codes | For the day when the phone is lost. |

Some texts keep the old words on purpose: the reference of a bank transfer ("Unicorn trade fund, ticket T-000214", fixed in docs/07 for the tax office), the exact words of the basic rules behind "The exact words", the contracts, and the pages of the operators, the test world and the admin. The test `apps/core/tests/test_everyday_words.py` reads all other texts and names those that use a word of the book.
