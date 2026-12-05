"""Builds scripts/metadata.json: upgraded titles, descriptions, hashtags and thumbnail text for every queued video.
Keyed by the ORIGINAL title (what the rendered video and schedule.json know it as). Applied at upload time."""
import json
from pathlib import Path

LONG = {  # original title: (new title, thumb top, thumb red, prop, setting, hook, hashtags)
 "How a Melted Candy Bar Actually Invented the Microwave": ("The Melted Candy Bar That Put a Microwave in Every Kitchen", "ONE CANDY BAR.", "CHANGED EVERY KITCHEN", "candy", "lab",
   "In 1945 an engineer walked past a radar tube and the chocolate in his pocket turned to goo. That accident became the most-used appliance on Earth.", "#history #inventions #microwave"),
 "How the Antwerp Diamond Heist Actually Happened": ("How Thieves Stole $100 Million in Diamonds and Got Caught by a Sandwich", "ONE SANDWICH.", "$100M BUSTED", "diamond", "office",
   "They beat a vault with ten layers of security, infrared, seismic sensors and a 100-million-combination lock. Then they threw away their lunch.", "#truecrime #heist #history"),
 "Why Blockbuster Went Bankrupt": ("Why Blockbuster Laughed at Netflix for $50 Million", "THEY SAID NO.", "$50 MILLION", "chart_down", "store",
   "In 2000 Netflix offered to sell itself to Blockbuster for $50 million. Blockbuster laughed them out of the room. Here's how that one 'no' ended a 9,000-store empire.", "#business #netflix #blockbuster"),
 "How Phineas Gage Survived an Iron Rod Through His Brain": ("The Man Who Survived an Iron Rod Through His Skull", "THROUGH HIS SKULL.", "HE LIVED", "skull", "outdoors_grass",
   "A 13-pound iron rod shot clean through Phineas Gage's head. He sat up and talked. What happened next changed how we understand the brain.", "#history #science #brain"),
 "How NASA Actually Saved Apollo 13": ("How NASA Saved Apollo 13 With Duct Tape and Cardboard", "DUCT TAPE.", "SAVED 3 LIVES", "rocket", "office",
   "200,000 miles from Earth, the air was turning poisonous. The fix had to be built from whatever was on board, and it had to fit a square into a round hole.", "#nasa #space #history"),
 "The Real Reason Coca-Cola Killed Its Own Recipe": ("Why Coca-Cola Killed Its Own Recipe and Lost Millions", "NEW COKE.", "79 DAYS OF RAGE", "chart_down", "office",
   "Coca-Cola changed the world's most famous recipe after 200,000 taste tests said people liked it better. America revolted. 79 days later, they surrendered.", "#business #cocacola #marketing"),
 "How the Hoover Dam Was Built in Five Years": ("How 21,000 Men Built the Hoover Dam in Just 5 Years", "5 YEARS.", "21,000 MEN", "bolt", "desert",
   "In the middle of the Great Depression, thousands of workers set out to plug the Colorado River with a wall of concrete so big it's still cooling today.", "#history #engineering #hooverdam"),
 "How D.B. Cooper Vanished With $200,000": ("How D.B. Cooper Jumped With $200,000 and Vanished Forever", "HE JUMPED.", "$200,000", "money", "office",
   "A quiet man in a dark suit hijacked a plane, collected $200,000 and parachuted into a storm at night. Over 50 years later, nobody knows who he was.", "#truecrime #mystery #dbcooper"),
 "The Rise and Fall of Nokia": ("How Nokia Lost 90% of Its Value in 6 Years", "40% OF ALL PHONES.", "GONE", "phone", "office",
   "In 2007 four in ten phones on Earth were Nokias. Six years later the company sold its phone business. This is how the king of phones fell.", "#business #nokia #iphone"),
 "What Really Happened in the Stanford Prison Experiment": ("The Famous Prison Experiment That Was Partly Staged", "6 DAYS.", "WAS IT STAGED?", "lock", "office",
   "For 50 years it was proof that ordinary people turn cruel. Then the recordings came out. Here's what really happened in that basement.", "#psychology #history #stanford"),
 "How Chernobyl Exploded": ("How Pressing the Off Button Blew Up Chernobyl", "ONE BUTTON.", "BLEW IT UP", "radiation", "factory",
   "At 1:23 in the morning, the button meant to shut Chernobyl's reactor down helped blow it apart. This is the minute-by-minute story.", "#history #chernobyl #disaster"),
 "How Monopoly's Real Inventor Was Erased": ("How Monopoly's Real Inventor Got Paid Just $500", "SHE INVENTED IT.", "PAID $500", "coin", "home",
   "Lizzie Magie invented the game in 1904 to show how landlords bankrupt everyone. Decades later a man sold it as his own and got rich. She got $500.", "#history #business #monopoly"),
}

SHORT = {  # original title: (new title, hook line, hashtags)
 "Why Onions Make You Cry": ("Why Onions Make You Cry (It's a Chemical Weapon)", "Cutting an onion sets off a tiny chemical attack aimed right at your eyes.", "#science #food #didyouknow"),
 "Why Stop Signs Have Eight Sides": ("Why Stop Signs Have Exactly 8 Sides", "It's the one shape you can recognize even from behind.", "#design #driving #didyouknow"),
 "The Real Reason Pen Caps Have a Hole": ("The Real Reason Pen Caps Have a Hole", "That tiny hole has saved lives.", "#design #didyouknow #facts"),
 "Why Almost Every Zipper Says YKK": ("Why Almost Every Zipper on Earth Says YKK", "Look at your zipper. One Japanese company makes about half of them.", "#business #didyouknow #ykk"),
 "Why Your Ice Cubes Are Cloudy": ("Why Your Ice Cubes Are Cloudy (and Bars' Aren't)", "The cloud is trapped air, and bars pay to get rid of it.", "#science #didyouknow #facts"),
 "How Egyptians Really Moved Giant Stones": ("How Egyptians Really Moved 2-Ton Stones", "No aliens. Just water, sand and a trick hidden in a tomb painting.", "#history #egypt #pyramids"),
 "How a Theft Made the Mona Lisa Famous": ("The Theft That Made the Mona Lisa Famous", "Before 1911 most people had never heard of it.", "#history #art #monalisa"),
 "Why Roman Concrete Heals Itself": ("Why 2,000-Year-Old Roman Concrete Heals Itself", "Ours cracks in decades. Theirs repairs its own cracks.", "#history #science #rome"),
 "How a Fake Army Fooled the Nazis": ("The Fake Army of Inflatable Tanks That Fooled the Nazis", "Artists, rubber tanks and fake radio chatter.", "#history #ww2 #didyouknow"),
 "Why Australia Lost a War to Emus": ("The Time Australia Lost a War to Emus", "Machine guns vs. 20,000 birds. The birds won.", "#history #australia #funny"),
 "Why McDonald's Is Secretly a Landlord": ("McDonald's Isn't a Burger Company. It's a Landlord.", "The real money isn't in the fries.", "#business #mcdonalds #money"),
 "Why Costco's Hot Dog Never Gets Pricier": ("Why Costco's Hot Dog Is Still $1.50 Since 1985", "The founder reportedly said: raise it and I'll kill you.", "#business #costco #money"),
 "How Airline Miles Became Worth Billions": ("Why Airline Miles Are Worth More Than the Airline", "Some airlines' loyalty programs are valued above the airline itself.", "#business #travel #money"),
 "Why Nobody Owns Rolex": ("Why Nobody Owns Rolex", "No shareholders, no owner, no stock. Here's how.", "#business #rolex #money"),
 "Kodak Invented the Thing That Broke It": ("Kodak Invented the Digital Camera, Then It Destroyed Them", "They built it in 1975 and hid it.", "#business #kodak #history"),
 "Why You Can't Tickle Yourself": ("Why You Can't Tickle Yourself", "Your brain spoils the surprise before it happens.", "#science #brain #didyouknow"),
 "Why Ice Cream Stabs You in the Forehead": ("Why Ice Cream Gives You Brain Freeze", "It's not your brain. It's a nerve in your mouth panicking.", "#science #body #didyouknow"),
 "Why Your Fingers Wrinkle in the Bath": ("Why Your Fingers Wrinkle in the Bath (It's on Purpose)", "Your body does it on purpose, like rain tires.", "#science #body #didyouknow"),
 "Why Yawning Has Nothing to Do With Oxygen": ("Yawning Has Nothing to Do With Oxygen", "Scientists think it's cooling your brain.", "#science #body #didyouknow"),
 "Why the Ten Percent Brain Myth Is Wrong": ("You Don't Only Use 10% of Your Brain", "The myth that just won't die.", "#science #brain #myths"),
 "Why Airplane Windows Are Never Square": ("Why Airplane Windows Are Never Square", "Square windows tore planes apart mid-air.", "#aviation #engineering #didyouknow"),
 "Why Death Valley Rocks Move By Themselves": ("The Rocks in Death Valley That Move by Themselves", "Nobody saw them move for 70 years. Then someone did.", "#science #mystery #nature"),
 "Why CAPTCHAs Make You Pick Traffic Lights": ("Why CAPTCHAs Make You Click Traffic Lights", "You've been doing free work the whole time.", "#tech #google #didyouknow"),
 "Why Are Flamingos Pink?": ("Flamingos Aren't Actually Pink", "They're born grey. Their food dyes them.", "#animals #nature #didyouknow"),
 "Why the Ocean's Deepest Spot Could Crush You": ("What the Deepest Spot in the Ocean Would Do to You", "Like 50 jumbo jets stacked on your body.", "#ocean #science #scary"),
 "Why Wombats Poop Perfect Cubes": ("Why Wombats Poop Perfect Cubes", "The only animal on Earth that does this.", "#animals #nature #funny"),
 "Why Ketchup Was Once Sold as Medicine": ("Ketchup Was Once Sold as Medicine", "In the 1830s, it came in pill form.", "#history #food #weird"),
 "Why Golf Balls Have Dimples": ("Why Golf Balls Have Dimples", "A smooth ball would fly half as far.", "#science #sports #didyouknow"),
 "The Pringles Inventor Was Buried in a Can": ("The Pringles Inventor Was Buried in a Pringles Can", "His last wish, and his family did it.", "#history #food #weird"),
 "Why Singapore Banned Chewing Gum": ("Why Chewing Gum Is Banned in Singapore", "It started with a jammed train door.", "#travel #singapore #weird"),
 "Why Steel Ships Don't Sink": ("Why a 100,000-Ton Steel Ship Doesn't Sink", "A steel bolt sinks. A steel ship floats. Here's why.", "#science #ships #didyouknow"),
 "Why Your Phone Battery Dies Faster in the Cold": ("Why Your Phone Dies in the Cold", "Your battery isn't empty. It's frozen.", "#tech #science #iphone"),
 "Why Planes Leave White Trails in the Sky": ("What Those White Lines Behind Planes Really Are", "They're clouds, made by the engine.", "#aviation #science #didyouknow"),
 "Why Mirrors Flip Left and Right but Not Up and Down": ("Mirrors Don't Actually Flip Left and Right", "Your brain is the one doing it.", "#science #mindblown #didyouknow"),
 "Why Bridges Have Gaps in Them": ("Why Bridges Have Gaps in Them", "Without them, bridges would tear themselves apart.", "#engineering #science #didyouknow"),
 "Why Elevators Have Mirrors": ("The Real Reason Elevators Have Mirrors", "It's not for checking your hair.", "#design #psychology #didyouknow"),
 "The Con Man Who Sold the Eiffel Tower": ("The Con Man Who Sold the Eiffel Tower. Twice.", "He sold it for scrap, then came back to do it again.", "#history #truecrime #scam"),
 "Why Vikings Never Wore Horned Helmets": ("Vikings Never Wore Horned Helmets", "Blame an 1876 opera costume designer.", "#history #vikings #myths"),
 "The Dancing Plague of 1518": ("The Dancing Plague: People Danced Until They Dropped", "In 1518 hundreds of people couldn't stop dancing.", "#history #weird #mystery"),
 "Why Napoleon Wasn't Actually Short": ("Napoleon Wasn't Actually Short", "He was average height. British cartoons did the rest.", "#history #napoleon #myths"),
 "The Great Boston Molasses Flood": ("The Day a 25-Foot Wave of Molasses Hit Boston", "Molasses moving 35 mph through the streets.", "#history #disaster #weird"),
 "When a Pope Put a Corpse on Trial": ("When a Pope Put a Dead Body on Trial", "They dug him up and made him stand trial.", "#history #weird #dark"),
 "How IKEA Makes Money Selling Cheap Furniture": ("How IKEA Makes Billions Selling Cheap Furniture", "The maze is on purpose.", "#business #ikea #money"),
 "Why Gas Prices End in Nine Tenths of a Cent": ("Why Gas Prices End in 9/10 of a Cent", "A 1930s trick that never went away.", "#business #money #didyouknow"),
 "Why Casinos Have No Clocks": ("Why Casinos Have No Clocks or Windows", "Every detail is designed to keep you playing.", "#psychology #money #casino"),
 "Nintendo Started as a Playing Card Company": ("Nintendo Is Over 130 Years Old and Started With Playing Cards", "Before Mario, they tried taxis and instant rice.", "#business #nintendo #gaming"),
 "Why Airlines Overbook Flights": ("Why Airlines Sell More Seats Than They Have", "It's math, and it makes them millions.", "#business #travel #money"),
 "How LEGO Almost Went Bankrupt": ("How LEGO Almost Went Bankrupt", "Too many ideas nearly killed the world's biggest toy brand.", "#business #lego #money"),
 "Why Walking Through a Door Makes You Forget": ("Why Walking Through a Door Makes You Forget", "Doorways literally reset your memory.", "#psychology #brain #didyouknow"),
 "Why Time Speeds Up as You Get Older": ("Why Time Speeds Up as You Get Older", "And how to slow it back down.", "#psychology #brain #mindblown"),
 "Why Your Stomach Growls": ("Why Your Stomach Growls", "It's not always hunger. It's a cleaning crew.", "#science #body #didyouknow"),
 "Why You Get Goosebumps": ("Why You Still Get Goosebumps", "A leftover from when we were covered in fur.", "#science #body #evolution"),
 "Why Songs Get Stuck in Your Head": ("Why Songs Get Stuck in Your Head (and How to Stop It)", "Science found a cure, and it's chewing gum.", "#psychology #music #brain"),
 "Why You Jerk Awake When Falling Asleep": ("Why You Jolt Awake Right as You Fall Asleep", "Your brain thinks you're falling out of a tree.", "#science #sleep #brain"),
 "Why Space Is Completely Silent": ("Why Space Is Completely Silent", "A supernova next door would make zero sound.", "#space #science #didyouknow"),
 "Why Planes Don't Fly in Straight Lines on a Map": ("Why Planes Fly Curved Routes on a Map", "The curve is actually the shortcut.", "#aviation #maps #mindblown"),
 "How GPS Knows Exactly Where You Are": ("How GPS Knows Exactly Where You Are", "It only works because of Einstein.", "#tech #science #space"),
 "Lightning Does Strike the Same Place Twice": ("Lightning Does Strike Twice", "The Empire State Building gets hit about 20 times a year.", "#science #weather #myths"),
 "Why Sunsets Are Red When the Sky Is Blue": ("Why Sunsets Are Red When the Sky Is Blue", "Same sunlight, longer trip.", "#science #nature #didyouknow"),
 "Why Volcanoes Make Their Own Lightning": ("Why Volcanoes Make Their Own Lightning", "Ash clouds turn into giant batteries.", "#science #nature #volcano"),
 "Why Octopuses Have Three Hearts": ("Why Octopuses Have 3 Hearts and Blue Blood", "And one of the hearts stops when they swim.", "#animals #ocean #didyouknow"),
 "Why Cats Knock Things Off Tables": ("Why Cats Knock Things Off Tables", "It's not spite. Mostly.", "#cats #animals #funny"),
 "Why Honey Never Spoils": ("Why Honey Never Spoils", "3,000-year-old honey from Egyptian tombs is still edible.", "#food #science #didyouknow"),
 "How Doritos Were Born at Disneyland": ("Doritos Were Invented at Disneyland", "From leftover tortillas behind a restaurant in the park.", "#food #business #disney"),
 "Why Switzerland Bans Owning Just One Guinea Pig": ("In Switzerland It's Illegal to Own Just One Guinea Pig", "They even rent out companions.", "#animals #weird #laws"),
 "Why Crows Hold Grudges": ("Crows Remember Your Face and Hold Grudges", "And they teach their kids to hate you too.", "#animals #birds #mindblown"),
}

LONG_FOOTER = ("\n\nNew story every Wednesday and Saturday, plus daily Shorts. Subscribe so you don't miss the next one.")
SHORT_FOOTER = "\n\nFollow for a new 60-second story every day."

out = {}
for old, (title, top, red, prop, setting, hook, tags) in LONG.items():
    out[old.lower()] = {"title": title, "hook": hook + LONG_FOOTER, "hashtags": tags,
                        "thumb": {"top": top, "red": red, "prop": prop, "setting": setting, "expression": "shocked"}}
for old, (title, hook, tags) in SHORT.items():
    t = f"{title} #shorts"
    assert len(t) <= 100, t
    out[old.lower()] = {"title": t, "hook": hook + SHORT_FOOTER, "hashtags": tags + " #shorts"}
Path(__file__).with_name("metadata.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
print(len(LONG), "long +", len(SHORT), "shorts")
