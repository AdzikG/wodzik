"""Word lists of the programming languages, most frequent first (the order sets the weight).

Written by hand from the languages' own keywords, built-in functions and the names most code
uses; keywords and function names are facts about a language, not anyone's text.
Words are separated by white space; a word may hold letters, digits, _ and, in some lists, -.
"""

# Words that names are made of, in every language: added after the language's own words, weighted lower.
COMMON = """
user name id value key data item list count index result text line file path type status state error
message response request config settings options total size length start end first last next prev current
new old max min sum time date number amount price order product account email password url api client
server source target input output content title body header label button item items users values keys
get set add remove update delete create load save read write open close find search filter sort check
is has can should enable enabled disabled visible hidden active selected default temp buffer cache queue
stack node tree parent child children map group category tag level score rank point position offset
width height color image icon page view model controller service manager handler helper util utils
event events callback listener timer task job worker process thread lock session token auth login
logout register message messages notification payload params query table row column field record
entry entries format parse validate convert build init setup reset clear apply render draw show hide
toggle select click change submit send receive fetch post put patch upload download import export
"""

PYTHON = """
self def return if import in for None from else print True False not and is len elif class try
except with as or range raise str int list dict __init__ append while lambda yield pass break
continue isinstance open enumerate super format get items keys values join split strip replace
startswith endswith lower upper os sys re json path Path typing Optional List Dict Any Callable
dataclass field property staticmethod classmethod abstractmethod assert global nonlocal del async
await finally Exception ValueError TypeError KeyError IndexError RuntimeError NotImplementedError
AttributeError StopIteration set tuple bool float bytes type object sorted reversed zip map filter
sum min max abs round any all iter next hasattr getattr setattr repr id input exit main __name__
__main__ args kwargs result value key data item name text line lines file index count config
logger logging datetime time timedelta collections defaultdict Counter itertools functools partial
numpy np pandas pd requests pytest fixture mock match case encoding update pop extend insert remove
sort copy read write readlines close exists mkdir parent stem suffix glob subprocess run argparse
"""

JAVASCRIPT = """
const return function if this let import export from default else await async new true false null
undefined console log error warn for of in typeof instanceof class extends constructor super try
catch finally throw Error Promise resolve reject then map filter reduce forEach find includes push
length slice splice join split keys values entries Object Array JSON stringify parse String Number
Boolean Math Date setTimeout document window querySelector getElementById addEventListener fetch
response json require module exports interface type string number boolean any void unknown never
readonly private public protected static enum implements as keyof Record Partial useState useEffect
props React value data item result event element index options config args callback switch case
break continue while do delete yield get set Map Set target preventDefault innerHTML classList
"""

JAVA = """
public private static void return new String int if final this import class else null true false
boolean for List ArrayList Map HashMap System out println Override protected extends implements
interface try catch throw throws Exception RuntimeException IllegalArgumentException package long
double float char byte Integer Long Double Boolean Object get set add put size isEmpty equals
hashCode toString length stream collect Collectors Optional of while switch case break continue
default super abstract enum var record instanceof synchronized Thread StringBuilder append Arrays
Collections Set HashSet LocalDate Test assertEquals main args value result name id list map logger
Logger orElse filter forEach
"""

CSHARP = """
public private var return new string if void using static class this null true false int else async
await Task namespace foreach in for readonly get set bool List Dictionary Console WriteLine ToString
Count Add Length override protected internal virtual abstract interface sealed partial record struct
enum try catch finally throw Exception ArgumentNullException InvalidOperationException base out ref
params const decimal double float long object dynamic Select Where ToList FirstOrDefault Any OrderBy
System Linq IEnumerable IList Func Action nameof typeof is as switch case break default value Guid
DateTime Equals Main args ILogger logger HttpClient StringBuilder Append
"""

CPP = """
int return if include void char for const struct else std while sizeof NULL nullptr unsigned static
auto vector string cout endl cin printf scanf malloc free define ifdef ifndef endif pragma once
size_t uint8_t uint32_t int32_t bool true false double float long short break continue switch case
default typedef enum class public private protected virtual override template typename namespace
using new delete this main argc argv stdio stdlib memcpy memset strlen strcmp iostream map
unordered_map push_back size begin end make_unique unique_ptr shared_ptr move static_cast
const_cast operator inline extern volatile do union fprintf stderr exit assert
"""

SQL = """
SELECT FROM WHERE AND AS JOIN ON ORDER BY GROUP NULL NOT INSERT INTO VALUES UPDATE SET DELETE LEFT
INNER OR IN IS COUNT DISTINCT LIMIT DESC ASC CREATE TABLE PRIMARY KEY FOREIGN REFERENCES INT VARCHAR
TEXT DATE HAVING UNION ALL CASE WHEN THEN ELSE END LIKE BETWEEN EXISTS SUM AVG MIN MAX COALESCE CAST
ALTER ADD COLUMN DROP INDEX VIEW DEFAULT UNIQUE OUTER RIGHT FULL CROSS WITH TOP OFFSET FETCH ROWS
ONLY NOW CURRENT_DATE BEGIN COMMIT ROLLBACK TRANSACTION GRANT BOOLEAN DECIMAL TIMESTAMP SERIAL
AUTO_INCREMENT id name created_at updated_at user_id users status
"""

HTML_CSS = """
div class span a href p img src alt id style li ul button input type form label h1 h2 h3 section
header footer nav main table tr td th script link rel stylesheet meta title body html head display
flex grid margin padding color background background-color font-size font-weight font-family width
height max-width border border-radius position absolute relative fixed top left right bottom
z-index align-items justify-content center space-between gap flex-direction column row none block
inline-block auto important hover focus transition transform opacity overflow hidden text-align
line-height box-shadow cursor pointer px rem em vh vw var rgba media min-width solid inherit content
textarea select option value placeholder name data aria-label role svg path
"""

GIT = """
git status add commit push pull checkout switch log diff branch merge rebase stash fetch reset
restore clone remote tag show cherry-pick init config blame bisect reflog
-m -a -b -c -u -v -d -D -f -p -A --amend --all --oneline --graph --staged --cached --hard --soft
--force-with-lease --no-edit --rebase --continue --abort --set-upstream --global --list --stat
origin main master HEAD upstream pop apply list drop clear
feat fix docs refactor test chore style perf build ci revert wip
"""

SHELL = """
Get-ChildItem Where-Object Select-Object ForEach-Object Get-Content Set-Content Write-Host
Write-Output Get-Process Stop-Process Start-Process New-Item Remove-Item Copy-Item Move-Item
Test-Path Get-Item Invoke-WebRequest Import-Module Get-Help Out-File Sort-Object Measure-Object
Format-Table -Path -Recurse -Force -Filter -Name -ErrorAction -Encoding -Destination
foreach if else function param return true false null PSScriptRoot env
echo cd ls grep cat sudo export then fi do done for in while case esac chmod mkdir rm cp mv find
sed awk curl ssh source alias local read exit pwd touch head tail sort uniq wc xargs tar apt npm
pip python docker
""" + GIT
