# Unified Coding Standards

> Cross-repository standards consolidated from: `~/.codex/AGENTS.md`, `~/.augment/rules/global-coding-standards.md`, `~/.claude/CLAUDE.md`, Augment VSCode userRules, and pattern corpus at `~/.claude/code-review/code-inference/` (accessed via `mcp__code-inference-query__query`).
>
> **Language applicability**: §1–§16 are Python-focused. Language-specific rules live in the annexes: **§A TypeScript**, **§B SQL / Postgres**, **§C Rust**, **§D Configuration & Tooling**, **§E Forbidden Languages & Formats**. When working in TS/SQL/Rust, read §1–§2 + the relevant annex first; §3–§16 apply by analogy only. The spirit of each section applies broadly; the code examples in §3–§16 are Python-specific.
>
> **Authoritative source**: These standards trump all corpus examples. Where code in `~/.claude/code-review/code-inference/clean-code-python/`, `~/.claude/code-review/code-inference/fluent_python/`, `~/.claude/code-review/code-inference/design-patterns-python/`, `~/.claude/code-review/code-inference/example-code-2e/`, or `~/.claude/code-review/code-inference/google-coding-standards/` conflicts with these standards on typing, naming, style, or conventions, **these standards win**. The corpus provides patterns and idioms; this document defines the rules.
>
> **For code review agents**: Evaluate the proposed change against each section below. Flag violations by section number (e.g. "Violates §3.2 — function exceeds 40 LOC"). The debate round must include a standards-compliance check. Reference the code inference corpus using shorthand: `CC-Py §Variables.3` (Clean Code Python), `FP2e §Descriptors` (Fluent Python 2e), `DP-Py §Strategy` (Design Patterns Python), `Google §2.7` (Google Python Style Guide).
>
> **Tag-scoped retrieval**: corpus sections are also machine-tagged to this doc's own §-numbers (a starting set, not exhaustive) — call `mcp__code-inference-query__find_exemplars(standard_section="§6")` to pull exemplars for a specific section directly, instead of guessing a natural-language query. `mcp__code-inference-query__check_against_standards` runs a small set of mechanical AST checks (§3 function length, §3.10 walrus opportunity, §3.12 nesting depth, §6 ambiguous names, §13 bare except, §16 mutable defaults, §16.2 comprehension complexity) as a cheap pre-filter; requesting a parent section also runs its subsections. It never overrides the narrative judgment this document's rules require. In `/code-review-augment`, its gating-severity findings arm the Phase 4 standards hard gate; `info`-severity findings (§3.10) stay advisory.

---

## §1 Rule Priority

When rules conflict, resolve in this order:

1. Direct user instruction in the current session
2. Repository-local `AGENTS.md` / `CLAUDE.md` (domain-specific constraints)
3. **Language annex (§A–§E)** when working in that language — overrides §3–§16 examples
4. These unified standards (cross-repository defaults, §1–§16)
5. Agent-native defaults (Implementer, Augment, Claude base behavior)

§1 and §2 always apply regardless of language.

---

## §2 Context Policy

Before making any edit:
- Use `mcp__codebase-retrieval__codebase-retrieval` as the first context source before reading files manually.
- If Augment context appears stale or inconsistent with local files, note it and fall back to direct file inspection.
- Run `git status` before editing to avoid clobbering in-progress work.
- When editing a `.ts` / `.tsx` / `.sql` / `.rs` / `.toml` / `.json` file, consult the relevant language annex (§A–§E) **before** §3–§16. The annex rules override the Python examples for that language.

**DO THIS** — retrieve before inferring:
```python
# 1. Query Augment index for context
# 2. Read the actual file to confirm
# 3. Then make your edit
```

**NOT THIS** — guessing from file names alone:
```python
# Assume retry logic is in utils/http.py because the name sounds right
# Edit it without reading first
```

---

## §3 Anti-Bloat

### §3.1 YAGNI

Every abstraction must have 2+ concrete uses _right now_. No code for hypothetical future requirements.

**DO THIS:**
```python
def send_email(to, subject, body):
    smtp.send(to, subject, body)
```

**NOT THIS** — generalizing for a use case that doesn't exist yet:
```python
def send_notification(
    channel: NotificationChannel,
    payload: NotificationPayload,
    formatter: PayloadFormatter | None = None,
    retry_policy: RetryPolicy | None = None,
) -> NotificationResult: ...
```

### §3.2 Function Size

Functions must be ≤ 40 LOC. If longer, split by single responsibility — each function does one thing.

**DO THIS** — decompose into focused steps:
```python
def process_order(order: Order) -> Receipt:
    validated = _validate_order(order)
    charged = _charge_payment(validated)
    return _issue_receipt(charged)
```

**NOT THIS** — one function doing validation, charging, emailing, and logging:
```python
def process_order(order):
    # ... 80 lines of mixed concerns ...
```

### §3.3 Functions Do One Thing

*(Ref: CC-Py §Functions.1)*

If a function filters AND acts, split it.

**DO THIS:**
```python
def get_active_clients(clients):
    return [c for c in clients if c.active]


def email_clients(clients):
    for client in get_active_clients(clients):
        email(client)
```

**EVEN BETTER** — use generators for lazy evaluation:
```python
def active_clients(clients):
    return (c for c in clients if c.active)


def email_clients(clients):
    for client in active_clients(clients):
        email(client)
```

**NOT THIS** — filter and act in the same function:
```python
def email_clients(clients):
    for client in clients:
        if client.active:
            email(client)
```

### §3.4 Function Arguments (2 or Fewer)

*(Ref: CC-Py §Functions.2)*

More than 2-3 parameters signals a function doing too much. Bundle related parameters into a dataclass.

**DO THIS:**
```python
@dataclass
class MenuConfig:
    title: str
    body: str
    button_text: str
    cancellable: bool = False


def create_menu(config: MenuConfig): ...
```

**NOT THIS:**
```python
def create_menu(title, body, button_text, cancellable): ...
```

### §3.5 No Boolean Flag Parameters

*(Ref: CC-Py §Functions.3)*

A boolean parameter means the function has two code paths — split it.

**DO THIS:**
```python
def create_file(name):
    Path(name).touch()


def create_temp_file(name):
    (Path(gettempdir()) / name).touch()
```

**NOT THIS:**
```python
def create_file(name, temp):
    if temp:
        (Path(gettempdir()) / name).touch()
    else:
        Path(name).touch()
```

### §3.6 One Level of Abstraction Per Function

*(Ref: CC-Py §Functions.4)*

If a function mixes high-level orchestration with low-level detail, split it.

**DO THIS:**
```python
def parse_document(code):
    tokens = tokenize(code)
    tree = parse(tokens)
    for node in tree:
        process(node)
```

**NOT THIS:**
```python
def parse_document(code):
    regexes = [...]
    statements = code.split("\n")
    tokens = []
    for regex in regexes:
        for statement in statements:
            # low-level tokenization mixed with high-level parsing
            ...
    ast = []
    for token in tokens:
        ...
    for node in ast:
        ...
```

### §3.7 No Speculative Interfaces

Do not add base classes, protocols, or ABCs unless there are 2+ concrete implementations needed immediately. (Exception: SDK Facade wrappers — see §4.10.)

**NOT THIS** — ABC with a single concrete implementation:
```python
class BaseProcessor(ABC):
    @abstractmethod
    def process(self, data): ...


class ConcreteProcessor(BaseProcessor):  # the only implementation
    def process(self, data): ...
```

### §3.8 No Drive-By Cleanups

Do not rename variables, reformat, or refactor code that is not directly related to the task.

**NOT THIS** — while fixing a bug in `calculate_total()`, also renaming `tmp` to `subtotal`, reformatting imports, and adding type hints to unrelated functions.

### §3.9 Match Existing Code Density

If surrounding code is terse, stay terse. Do not introduce ceremony the rest of the file doesn't use.

### §3.10 Walrus Operator (`:=`)

Use the walrus operator to eliminate repeated expensive calls and reduce nesting.

**DO THIS** — validate-and-use:
```python
if (user := get_user(user_id)) is not None:
    send_welcome(user)
```

**NOT THIS:**
```python
user = get_user(user_id)
if user is not None:
    send_welcome(user)
```

**DO THIS** — avoid repeated expensive calls:
```python
if (result := expensive_compute()).is_valid:
    process(result)
```

**DO THIS** — cleaner comprehensions:
```python
results = [clean for raw in items if (clean := transform(raw))]
```

**NOT THIS:**
```python
results = []
for raw in items:
    clean = transform(raw)
    if clean:
        results.append(clean)
```

**DO THIS** — while-loop with inline read:
```python
while chunk := file.read(8192):
    process(chunk)
```

**DO THIS** — reduce nesting with regex:
```python
if match := pattern.search(text):
    return match.group(1)
```

**Walrus limitations** (these are syntax errors):
```python
# Cannot assign to attributes
self.x := val        # SyntaxError
# Fix: val := compute(); self.x = val

# Cannot assign to subscripts
data[key] := val     # SyntaxError
# Fix: val := compute(); data[key] = val

# Cannot use in lambda body
lambda: x := 5       # SyntaxError
# Fix: use a def instead
```

### §3.11 DRY — Don't Repeat Yourself

*(Ref: CC-Py §DRY)*

If two functions share 80%+ of their logic, extract the common part.

**DO THIS:**
```python
@dataclass
class Employee:
    experience: float
    github_link: str


def get_employee_list(employees):
    return [{"experience": e.experience, "github_link": e.github_link} for e in employees]
```

**NOT THIS** — near-identical `Developer` and `Manager` classes with duplicate list functions:
```python
class Developer:
    experience: float
    github_link: str


class Manager:
    experience: float
    github_link: str


def get_developer_list(developers): ...  # same logic
def get_manager_list(managers): ...  # same logic
```

### §3.12 Nesting Depth

*(Ref: CC §Functions — "functions should not be large enough to hold nested structures"; Google §2.7)*

Function bodies MUST NOT exceed **four levels** of nested blocks. The function
body itself is level zero; each `if`, `for`, `while`, `with`, `try`, or `match`
adds one. Deep nesting is the structural symptom whose usual causes already have
rules: unguarded edge cases (§3.3), mixed abstraction levels (§3.6), and
if/else chains that should be comprehensions (§16.2) or a walrus guard (§3.10).

Prefer, in order: **guard clauses** that return early, **extraction** of the
inner block into a named function, then **comprehensions** or `any()`/`all()`
for the filter-and-collect shape.

**DO THIS** — guard clauses keep the body flat:
```python
def process(order):
    if order is None:
        return None
    if not order.items:
        return None
    if (customer := lookup(order.customer_id)) is None:
        return None
    return [charge(item, customer) for item in order.items if item.billable]
```

**NOT THIS** — five levels for the same logic:
```python
def process(order):
    if order is not None:
        if order.items:
            customer = lookup(order.customer_id)
            if customer is not None:
                results = []
                for item in order.items:
                    if item.billable:
                        results.append(charge(item, customer))
                return results
    return None
```

**Exemptions.** Depth from `try`/`except` required for genuine resource cleanup
(§16.8), and `match` statements whose arms are flat, do not count toward the
limit — both are dispatch structures, not control-flow nesting.

**Mechanical enforcement.** Ruff `PLR1702` (`max-nested-blocks = 4`) and `C901`
complexity flag this class in CI; `mcp__code-inference-query__check_against_standards`
detects it as §3.12 at review time.

---

## §4 Scope and Change Discipline

### §4.1 One Concern Per Change

Do not mix concerns in a single commit or PR.

**DO THIS:** Fix the off-by-one error in pagination. Separate commit.
**NOT THIS:** Fix the off-by-one error AND refactor the pagination class AND update its tests AND rename the module.

### §4.2 Minimal Diff Footprint

Prefer edits that touch fewer files and fewer lines.

**DO THIS:**
```python
if retries > MAX_RETRIES:  # change one condition
```

**NOT THIS** — restructuring the entire retry loop to fix one edge case.

### §4.3 Architecture Preservation

Do not restructure modules, rename packages, or move files unless explicitly asked. If you believe a restructure is warranted, flag it in review — do not do it.

### §4.4 Thin Interface Layers

Keep CLI/API/UI layers thin. Business logic belongs in service or domain layers.

**DO THIS:**
```python
@app.route("/charge")
def charge():
    result = payment_service.charge(request.json)
    return jsonify(result)
```

**NOT THIS:**
```python
@app.route("/charge")
def charge():
    # 60 lines of payment logic directly in the route handler
    customer = db.query(Customer).filter_by(id=request.json["id"]).first()
    if not customer:
        ...
    card = stripe.Card.retrieve(customer.stripe_id)
    ...
```

### §4.5 File Change Limit

**Ask before changes touching more than 5 files** unless scope was pre-approved.

### §4.6 Generated Artifacts

Do not hand-edit generated files. Edit the source and regenerate.

**NOT THIS:** editing `schema_migrations/0042_add_user_table.sql` directly.
**DO THIS:** edit the model definition and run `make migrate`.

### §4.7 Single Responsibility Principle

*(Ref: CC-Py §Classes.SRP)*

A class should have only one reason to change.

**DO THIS:**
```python
def get_version(pkg_name):
    return metadata.version(pkg_name)


class VersionCommentElement:
    def __init__(self, version):
        self.version = version

    def render(self):
        print(f"<!-- Version: {self.version} -->")
```

**NOT THIS** — class that retrieves AND renders:
```python
class VersionCommentElement:
    def get_version(self):
        return metadata.version("pip")

    def render(self):
        print(f"<!-- Version: {self.get_version()} -->")
```

### §4.8 Open/Closed Principle

*(Ref: CC-Py §Classes.OCP)*

Design classes so new behavior is added by extension (subclasses, mixins), not modification.

**DO THIS** — extractable `render_body()` method invites subtype overrides:
```python
class View:
    content_type = "text/plain"

    def render_body(self):
        return "Welcome to my web site"

    def get(self, request):
        return Response(status=200, content_type=self.content_type, body=self.render_body())


class TemplateView(View):
    content_type = "text/html"
    template_file = "index.html"

    def render_body(self):
        with open(self.template_file) as f:
            return f.read()
```

**NOT THIS** — subclass overrides entire `get()` method, freezing the parent:
```python
class TemplateView(View):
    def get(self, request):
        with open("index.html") as f:
            return Response(status=200, content_type="text/html", body=f.read())
```

### §4.9 Dependency Inversion

*(Ref: CC-Py §Classes.DIP)*

Depend on abstractions (protocols, interfaces), not concrete implementations. Pass dependencies in, don't create them inside the function.

**DO THIS** — accept a write-like object:
```python
class Echo:
    def write(self, value):
        return value


writer = csv.writer(Echo(), delimiter=";")
return StreamingHttpResponse(
    (writer.writerow(row) for row in rows),
    content_type="text/csv",
)
```

**NOT THIS** — manipulate `StringIO` internals to work around the writer:
```python
buffer_ = StringIO()
writer = csv.writer(buffer_)
for row in rows:
    writer.writerow(row)
    buffer_.seek(0)
    data = buffer_.read()
    buffer_.seek(0)
    buffer_.truncate()
    yield data
```

### §4.10 SDK Facade Mandate

*(Ref: CC-Py §Classes.DIP, §4.4, §4.9)*

Every third-party SDK (LLM providers, payment gateways, storage services, observability clients) MUST be accessed through a Facade module. Direct SDK imports outside the Facade are forbidden in service and domain layers. Facade configuration uses a frozen dataclass or `BaseSettings`, not positional arguments.

§3.7 exemption: Facade wrappers are permitted even with a single concrete implementation, because the boundary they protect is the third-party API surface, not an internal abstraction. The value — testability, swap cost, blast-radius containment — is immediate.

**DO THIS** — wrap the SDK behind a Facade with a config dataclass:
```python
@dataclass(frozen=True)
class LLMConfig:
    model: str
    temperature: float
    max_tokens: int


class LLMFacade:
    def __init__(self, config: LLMConfig):
        self._client = anthropic.Anthropic()
        self._config = config

    def complete(self, system: str, user: str) -> str:
        resp = self._client.messages.create(
            model=self._config.model,
            max_tokens=self._config.max_tokens,
            temperature=self._config.temperature,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return resp.content[0].text
```

**NOT THIS** — call the SDK directly with inline args scattered across service code:
```python
def analyze(text: str) -> str:
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4096,
        temperature=0.7,
        system="You are a helpful assistant.",
        messages=[{"role": "user", "content": text}],
    )
    return resp.content[0].text
```

When interchangeability is needed (e.g., swapping Anthropic for OpenAI), upgrade from a bare Facade to Facade + Protocol per §4.9 and §14.11.

Cross-ref: §4.4 (thin interface layers), §4.9 (dependency inversion), §3.7 (exemption for facades), §16.11 (externalize config values).

---

## §5 Comments

**The rule**: Only comment code that cannot explain itself through naming and structure. If you need a comment to explain what a line does, rename the variable or function instead.

### §5.1 Never Restate the Code

**NOT THIS:**
```python
counter += 1  # increment counter
if user.is_active:  # check if user is active
```

### §5.2 Never Mirror Function Names in Docstrings

**NOT THIS:**
```python
def get_user_by_id(user_id: int) -> User:
    """Get a user by their ID."""
```

### §5.3 Never Leave Commented-Out Code

**NOT THIS:**
```python
# result = old_calculate(x)
result = new_calculate(x)
```

Delete it. Git has history.

### §5.4 Explain Non-Obvious Decisions

**DO THIS:**
```python
# Retry up to 3 times: the payment gateway returns 503 transiently
# during peak hours and recovers within ~2 seconds.
for attempt in range(3):
    ...
```

### §5.5 Warn About Footguns

**DO THIS:**
```python
# WARNING: do not call inside a transaction — it commits internally
archive_old_records()
```

### §5.6 Explain Intentional "Wrong" Code

**DO THIS:**
```python
time.sleep(0.1)  # give the subprocess time to bind its port before we connect
```

### §5.7 Use Naming Instead of Comments

*(Ref: CC-Py §Variables.3, §Variables.5)*

**DO THIS:**
```python
SECONDS_IN_A_DAY = 60 * 60 * 24
time.sleep(SECONDS_IN_A_DAY)
```

**NOT THIS:**
```python
time.sleep(86400)  # What is 86400?
```

**DO THIS:**
```python
inactive_users = db.query(User).filter(User.last_login < cutoff)
```

**NOT THIS:**
```python
# get users who haven't logged in for 90 days
u = db.query(User).filter(User.last_login < cutoff)
```

### §5.8 Mark Incomplete Work

**DO THIS:**
```python
# TODO(agent): replace with streaming once upstream API supports it
# FIXME(agent): breaks if payload exceeds 10MB — see issue #482
```

---

## §6 Naming

*(Ref: CC-Py §Variables)*

### §6.1 Meaningful and Pronounceable Names

**DO THIS:**
```python
current_date = datetime.date.today().strftime("%y-%m-%d")
```

**NOT THIS:**
```python
ymdstr = datetime.date.today().strftime("%y-%m-%d")
```

### §6.2 Consistent Vocabulary

Use the same word for the same concept throughout the codebase.

**DO THIS:**
```python
def get_user_info(): ...
def get_user_data(): ...
def get_user_record(): ...
```

**NOT THIS** — three different words for the same entity:
```python
def get_user_info(): ...
def get_client_data(): ...
def get_customer_record(): ...
```

### §6.3 Searchable Names

Extract magic numbers into named constants.

**DO THIS:**
```python
SECONDS_IN_A_DAY = 60 * 60 * 24
time.sleep(SECONDS_IN_A_DAY)
```

**NOT THIS:**
```python
time.sleep(86400)
```

### §6.4 Explanatory Variables

*(Ref: CC-Py §Variables.4)*

Name subpatterns and intermediate results instead of using opaque indices.

**DO THIS:**
```python
city_zip_regex = r"^[^,\\]+[,\\\s]+(?P<city>.+?)\s*(?P<zip_code>\d{5})?$"
if matches := re.match(city_zip_regex, address):
    print(f"{matches['city']}, {matches['zip_code']}")
```

**NOT THIS:**
```python
matches = re.match(r"^[^,\\]+[,\\\s]+(.+?)\s*(\d{5})?$", address)
if matches:
    print(f"{matches[1]}: {matches[2]}")
```

### §6.5 No Redundant Context

If the class name tells you something, don't repeat it in attributes.

**DO THIS:**
```python
class Car:
    make: str
    model: str
    color: str
```

**NOT THIS:**
```python
class Car:
    car_make: str
    car_model: str
    car_color: str
```

### §6.6 Avoid Mental Mapping

Don't force readers to remember what a single-letter variable means.

**DO THIS:**
```python
locations = ("Austin", "New York", "San Francisco")
for location in locations:
    print(location)
```

**NOT THIS:**
```python
seq = ("Austin", "New York", "San Francisco")
for item in seq:
    print(item)
```

### §6.7 Function Names Say What They Do

**DO THIS:**
```python
class Email:
    def send(self): ...
```

**NOT THIS:**
```python
class Email:
    def handle(self): ...
```

### §6.8 Use Default Arguments Instead of Conditionals

**DO THIS:**
```python
def create_micro_brewery(name="Hipster Brew Co."):
    slug = hashlib.sha1(name.encode()).hexdigest()
```

**NOT THIS:**
```python
def create_micro_brewery(name):
    name = "Hipster Brew Co." if name is None else name
    slug = hashlib.sha1(name.encode()).hexdigest()
```

---

## §7 Type Hints Policy

**Default: Omit type hints. Only add them when their absence would cause a real bug or genuine ambiguity that names and context cannot resolve.**

Type hints are opt-in, not opt-out. A function with no annotations and a clear name is preferred over the same function cluttered with obvious types. The bar for adding a type hint is: "Would a competent developer misuse this function without the hint?"

> **TypeScript inverts this default.** TS uses mandatory typing at module boundaries and at every external-input parse site. See §A.1 (strict tsconfig) and §A.2 (no `any`, no `as` casts outside Zod boundaries). §7.3 (type correctness > type coverage) still applies to TS.
> **Rust inverts this default too.** Rust types are mandatory; the policy that applies is §C.4 (newtype pattern over bare primitives).

### §7.1 When to Type (the short list)

Add type hints **only** for:

1. **Union/Optional returns** — when `None` or multiple types are possible and the name doesn't make it obvious:
```python
def find_user(query, users) -> User | None: ...
```

2. **Callbacks and higher-order functions** — when the caller needs to know the expected signature:
```python
def retry(action: Callable[[], T], max_attempts=3) -> T: ...
```

3. **Protocol definitions** — structural typing requires annotations:
```python
class GooseLike(Protocol):
    def honk(self, times: int) -> None: ...
```

4. **Non-obvious return types** — when the return type cannot be inferred from the function name:
```python
def _parse_flags(raw) -> dict[str, bool]: ...
```

5. **Library/package boundaries** — public APIs consumed by external callers who cannot read the source.

### §7.2 When NOT to Type (everything else)

**Skip annotations when the name and context make the type obvious.** This applies to public AND private functions.

```python
# No hints needed — names are self-documenting
def deactivate_user(user): ...


def get_user_by_email(email, users): ...


def _normalize_email(raw):
    return raw.strip().lower()


def test_user_can_login():
    user = create_user("alice")
    assert user.login() is True
```

### §7.3 Type Correctness Over Type Coverage

When annotations DO exist, they must be **correct**. A wrong annotation is worse than no annotation.

- A wrong return type is a bug. Flag it.
- An unnecessary annotation on an obvious function is over-typing clutter. Flag it.
- A missing annotation on an obvious function is fine. Do NOT flag it.
- Do NOT pad reviews with "add type hints to X" suggestions. Type coverage is not a goal.

### §7.4 Avoid Over-Verbose Typing

If you must type a complex signature, use a named type alias:

```python
Item = tuple[str, int, dict[str, Any] | None]
def process(items: list[Item]) -> list[dict[str, Any]]:
```

### §7.5 Accept Abstract Types, Return Concrete Types

When annotations are present on parameters, use the most general type the function needs:
- Only iterating? → `Iterable[T]`
- Need indexing or length? → `Sequence[T]`
- Need key lookup? → `Mapping[K, V]`
- Returning a collection? → concrete type (`list`, `dict`, `set`)

### §7.6 Use Structural Subtyping Over Inheritance

*(Ref: FP2e §Protocols)*

```python
# DO THIS — Protocol for duck typing
class GooseLike(Protocol):
    def honk(self, times: int) -> None: ...
```

---

## §8 Testing Policy

### §8.1 Test Size and Focus

Tests must be ≤ 25 LOC with one clear behavior target.

**DO THIS:**
```python
def test_charge_returns_receipt_on_success():
    result = charge_customer("cust_123", amount_cents=1000)
    assert result.status == "success"
    assert result.receipt_id is not None
```

**NOT THIS** — one test covering everything:
```python
def test_charge_customer():
    # 80 lines testing success, failure, retry, and logging
```

### §8.2 Mock Boundaries, Not Internals

**DO THIS:**
```python
@patch("app.payments.stripe_client.charge")
def test_charge_retries_on_503(mock_charge):
    mock_charge.side_effect = [ServiceUnavailable(), {"id": "ch_123"}]
    ...
```

**NOT THIS:**
```python
@patch("app.payments.payment_service._calculate_fee")  # own internal
```

### §8.3 Regression Tests

Every bug fix must include a test named after the bug.

**DO THIS:**
```python
def test_pagination_does_not_skip_last_item_when_count_is_exact_multiple(): ...
```

### §8.4 No New Test Infrastructure

Do not add fixtures, conftest entries, or helpers unless the same pattern already exists nearby.

### §8.5 Skip Trivial Tests

**NOT THIS:**
```python
def test_user_has_name():
    u = User(name="Alice")
    assert u.name == "Alice"
```

---

## §9 Dependency and Commit Discipline

- **NEVER add a dependency** without explicit user approval. State what you need and why, then wait.
- **NEVER commit, push, or deploy** without explicit user approval.
- **NEVER create documentation files** unless the user explicitly requests it.
- **NEVER add a new config file** without approval.

Per-ecosystem lockfile and pinning rules live in **§D Configuration & Tooling**: §D.1 (`package.json` / `package-lock.json`), §D.6 (`npm ci` in CI), §D.7 (`pyproject.toml` / `uv.lock`), §D.8 (`Cargo.toml` / `Cargo.lock`).

**DO THIS:**
```
I need httpx for HTTP/2 support. It's not currently in requirements.txt —
shall I add it, or should I work around this with the existing requests library?
```

**NOT THIS** — quietly adding a library mid-task:
```
+ httpx>=0.27  # added because requests doesn't support HTTP/2
```

---

## §10 Multi-Agent and Collaboration Safety

### §10.1 Atomic Changes

Each edit must be independently revertible. Do not bundle unrelated changes.

### §10.2 No Orphaned Code

Do not add a function without a caller in the same change.

**NOT THIS:**
```python
def validate_webhook_signature(payload, secret):  # added but never called
    ...
```

### §10.3 Mark Incomplete Work

```python
# TODO(agent): replace with streaming once upstream API supports it
# FIXME(agent): breaks if payload exceeds 10MB — see issue #482
```

### §10.4 Surface Uncertainty

**DO THIS:**
```
I'm assuming `user.email` is always present — if it can be null, this will raise.
Can you confirm?
```

**NOT THIS:** silently assuming a schema and proceeding.

### §10.5 Stop When Blocked

If you've tried two approaches and both are failing, stop and ask.

---

## §11 Generated Asset Discipline

Generated files must never be hand-edited. Always trace back to the source of truth.

| Generated file type | Source of truth | Regeneration command |
|---------------------|----------------|----------------------|
| DB migration files | Model/schema definitions | `make migrate` / `alembic revision` |
| gRPC/protobuf clients | `.proto` files | `make proto` |
| OpenAPI clients | `openapi.yaml` | `make generate-client` |
| Compiled CSS/JS | Source files | `make build` |
| `package-lock.json` | `package.json` + `npm install` | `npm install` (never hand-edit) |
| `uv.lock` | `pyproject.toml` + `uv lock` | `uv lock` |
| `Cargo.lock` | `Cargo.toml` + `cargo` | `cargo update` (libraries: never commit) |
| `.next/`, `dist/`, `target/` | source files | `npm run build` / `cargo build` |

---

## §12 Project-Specific Overrides

Repository-local `AGENTS.md` and `CLAUDE.md` take precedence for domain-specific constraints. Examples of legitimate overrides:
- "Functions may be up to 60 LOC in this repo" — overrides §3.2
- "All database calls must go through the repository layer" — extends §4.4
- "Use `pytest-asyncio` for all async tests" — extends §8

---

## §13 Error Handling

> **TypeScript:** prefer discriminated-union `Result` shapes at module boundaries, throw `Error` subclasses internally. See §A.10 (exhaustive `switch` + `never`).
> **Rust:** `Result<T, E>` everywhere; `panic!` only in tests and unreachable invariants. See §C.2 (no `unwrap()` in production), §C.3 (`thiserror` for libs, `anyhow` for apps).
> **SQL:** raise typed Postgres errors; never `RAISE NOTICE` for control flow. See §B.10.

### §13.1 Avoid Side Effects in Functions

*(Ref: CC-Py §Functions.5)*

A function should take values in and return values out. If it must mutate state, make that explicit.

**DO THIS:**
```python
def split_name(name):
    first, last = name.split()
    return first, last


first, last = split_name("Ryan McDermott")
```

**NOT THIS** — mutating module-level state:
```python
fullname = "Ryan McDermott"


def split_into_first_and_last_name() -> None:
    global fullname
    fullname = fullname.split()  # now fullname is a list, not a string
```

### §13.2 Raise Specific Exceptions

**DO THIS:**
```python
class InsufficientFundsError(Exception):
    def __init__(self, balance, amount):
        self.balance = balance
        self.amount = amount
        super().__init__(f"Cannot withdraw {amount}: balance is {balance}")


def withdraw(amount):
    if amount > self.balance:
        raise InsufficientFundsError(self.balance, amount)
```

**NOT THIS:**
```python
def withdraw(amount):
    if amount > self.balance:
        raise Exception("Not enough money")
```

### §13.3 Return `NotImplemented` in Special Methods

*(Ref: FP2e §Operators)*

When a binary operator doesn't know how to handle the other operand, return `NotImplemented` — don't raise.

**DO THIS:**
```python
def __eq__(self, other):
    if isinstance(other, Vector):
        return len(self) == len(other) and all(a == b for a, b in zip(self, other))
    return NotImplemented  # let Python try other.__eq__
```

**NOT THIS:**
```python
def __eq__(self, other):
    return len(self) == len(other) and all(a == b for a, b in zip(self, other))
    # crashes if other doesn't have __len__
```

### §13.4 Use Dataclasses for Structured State

*(Ref: CC-Py §Functions.5, FP2e §Dataclasses)*

If a function's side effects come from managing structured state, use a dataclass.

**DO THIS:**
```python
@dataclass
class Person:
    name: str

    @property
    def name_as_first_and_last(self) -> list[str]:
        return self.name.split()
```

**NOT THIS** — mutating a global string:
```python
fullname = "Ryan McDermott"


def split_into_first_and_last_name():
    global fullname
    fullname = fullname.split()
```

---

## §14 Pythonic Idioms

*(Ref: FP2e, example-code-2e/)*

### §14.1 Use the Data Model (Special Methods)

*(Ref: FP2e §DataModel, example-code-2e/01-data-model/frenchdeck.py)*

Implement `__len__` and `__getitem__` to get iteration, slicing, `in`, and `sorted()` for free.

**DO THIS:**
```python
class FrenchDeck:
    ranks = [str(n) for n in range(2, 11)] + list("JQKA")
    suits = "spades diamonds clubs hearts".split()

    def __init__(self):
        self._cards = [Card(rank, suit) for suit in self.suits for rank in self.ranks]

    def __len__(self):
        return len(self._cards)

    def __getitem__(self, position):
        return self._cards[position]


# Now you get for free: len(deck), deck[0], deck[-1],
# for card in deck:, Card('Q','hearts') in deck, sorted(deck)
```

**NOT THIS** — writing explicit `get_card()`, `count()`, `contains()`, `iterate()` methods that reinvent Python protocols.

### §14.2 Always Implement `__repr__`

*(Ref: FP2e §DataModel, example-code-2e/01-data-model/vector2d.py)*

Every class should have a useful `__repr__` for debugging.

**DO THIS:**
```python
def __repr__(self):
    return f"Vector({self.x!r}, {self.y!r})"
```

**NOT THIS** — relying on default `<Vector object at 0x...>`.

### §14.3 Frozen Dataclasses for Value Objects

*(Ref: FP2e §Dataclasses, example-code-2e/05-data-classes/dataclass/coordinates.py)*

Immutable data with custom display:

**DO THIS:**
```python
@dataclass(frozen=True)
class Coordinate:
    lat: float
    lon: float

    def __str__(self):
        ns = "N" if self.lat >= 0 else "S"
        we = "E" if self.lon >= 0 else "W"
        return f"{abs(self.lat):.1f}°{ns}, {abs(self.lon):.1f}°{we}"
```

### §14.4 Use `field(default_factory=...)` for Mutable Defaults

**DO THIS:**
```python
@dataclass
class ClubMember:
    name: str
    guests: list = field(default_factory=list)
```

**NOT THIS** — shared mutable default:
```python
@dataclass
class ClubMember:
    name: str
    guests: list = []  # BUG: all instances share the same list
```

### §14.5 Generators Over Materialized Lists

*(Ref: FP2e §Iterators, example-code-2e/17-it-generator/)*

Use generators for lazy evaluation — don't build a full list if you only need to iterate.

**DO THIS:**
```python
def __iter__(self):
    for word in self.words:
        yield word
```

**NOT THIS:**
```python
def __iter__(self):
    return iter(self.words[:])  # unnecessary copy
```

**DO THIS** — `itertools` for arithmetic progression:
```python
import itertools


def aritprog_gen(begin, step, end=None):
    first = type(begin + step)(begin)
    ap_gen = itertools.count(first, step)
    if end is None:
        return ap_gen
    return itertools.takewhile(lambda n: n < end, ap_gen)
```

### §14.6 `yield from` for Delegation

*(Ref: FP2e §Generators, example-code-2e/17-it-generator/tree/)*

Use `yield from` to delegate to sub-generators instead of nested loops.

**DO THIS:**
```python
def tree(cls):
    yield cls.__name__, 0
    yield from sub_tree(cls)
```

**NOT THIS:**
```python
def tree(cls):
    yield cls.__name__, 0
    for item in sub_tree(cls):
        yield item
```

### §14.7 Descriptors for Reusable Validation

*(Ref: FP2e §Descriptors, example-code-2e/23-descriptor/bulkfood/)*

If the same validation logic applies to multiple attributes, use a descriptor.

**DO THIS:**
```python
class Quantity(Validated):
    def validate(self, name, value):
        if value <= 0:
            raise ValueError(f"{name} must be > 0")
        return value


class NonBlank(Validated):
    def validate(self, name, value):
        value = value.strip()
        if not value:
            raise ValueError(f"{name} cannot be blank")
        return value


class LineItem:
    description = NonBlank()
    weight = Quantity()
    price = Quantity()
```

**NOT THIS** — repeating validation in every `__init__` and setter:
```python
class LineItem:
    def __init__(self, description, weight, price):
        if not description.strip():
            raise ValueError("description cannot be blank")
        if weight <= 0:
            raise ValueError("weight must be > 0")
        if price <= 0:
            raise ValueError("price must be > 0")
        ...
```

### §14.8 Context Managers for Resource Cleanup

*(Ref: FP2e §ContextManagers, example-code-2e/18-with-match/mirror.py)*

Any setup/teardown pair should be a context manager.

**DO THIS:**
```python
class LookingGlass:
    def __enter__(self):
        self.original_write = sys.stdout.write
        sys.stdout.write = self.reverse_write
        return "JABBERWOCKY"

    def __exit__(self, exc_type, exc_value, traceback):
        sys.stdout.write = self.original_write
        if exc_type is ZeroDivisionError:
            print("Please DO NOT divide by zero!")
            return True  # suppress the exception
```

### §14.9 Interface Segregation with Small Protocols

*(Ref: CC-Py §Classes.ISP, FP2e §Protocols)*

Keep abstract interfaces small. Segregate unrelated capabilities.

**DO THIS:**
```python
class Loadable(Protocol):
    @classmethod
    def load(cls, name: str) -> Self: ...


class Saveable(Protocol):
    def save(self) -> None: ...


class PDFDocument(Loadable):
    # only implement what you actually need
    @classmethod
    def load(cls, name: str) -> PDFDocument: ...
```

**NOT THIS** — fat interface that forces unused implementations:
```python
class Persistable(ABC):
    @abstractmethod
    def load(cls, name: str): ...
    @abstractmethod
    def save(self) -> None: ...  # PDFDocument forced to implement this
    @property
    @abstractmethod
    def data(self) -> bytes: ...
```

### §14.10 Operator Overloading Conventions

*(Ref: FP2e §Operators, example-code-2e/16-op-overloading/vector_v8.py)*

When overloading operators, always implement `__r*__` methods and return `NotImplemented` for unsupported types.

**DO THIS:**
```python
def __add__(self, other):
    try:
        pairs = itertools.zip_longest(self, other, fillvalue=0.0)
        return Vector(a + b for a, b in pairs)
    except TypeError:
        return NotImplemented


def __radd__(self, other):
    return self + other
```

### §14.11 Abstraction Decision Ladder

*(Ref: FP2e §Protocols, CC-Py §Classes, PEP 544)*

Protocol > ABC > concrete base class. Choose the lightest abstraction that satisfies the need.

1. **Protocol** (structural subtyping) — default choice. Use when you do not control the implementing types, the interface is small (1–3 methods), and structural subtyping suffices. Cross-ref §7.6, §14.9.
2. **ABC** (nominal subtyping + shared defaults) — use only when 2+ implementations share template-method logic or must enforce a registration contract. Must still satisfy §3.7.
3. **Concrete base class** — permitted only for shallow, single-level reuse (e.g., a Django `View` subclass). Never more than one level deep for custom code.

Selection test: if you cannot name 2+ concrete implementations that exist today, use a Protocol. If the Protocol needs default method bodies, escalate to ABC.

**DO THIS** — Protocol first, ABC only when shared logic is needed:
```python
class Scorer(Protocol):
    def score(self, item: Item) -> float: ...


class WeightedScorer(ABC):
    @abstractmethod
    def raw_score(self, item: Item) -> float: ...

    def score(self, item: Item) -> float:
        return self.raw_score(item) * self.weight
```

**NOT THIS** — ABC with no shared behavior (use a Protocol instead):
```python
class BaseScorer(ABC):
    @abstractmethod
    def score(self, item: Item) -> float: ...


class SimpleScorer(BaseScorer):  # the only implementation; no shared logic
    def score(self, item: Item) -> float:
        return item.value
```

For TypeScript: discriminated unions (§A.4) for domain data; `abstract class` permitted only in service/infrastructure layers where template-method logic is needed. See §A.13.

Cross-ref: §7.6 (structural subtyping), §3.7 (2+ implementations rule), §14.9 (small protocols), §A.4 (TS discriminated unions).

---

## §15 Docstring Policy

### §15.1 Omit When Obvious

```python
def is_valid_email(email: str) -> bool: ...  # no docstring needed
def calculate_tax(amount: float, rate: float) -> float: ...  # no docstring needed
```

### §15.2 Include for Side Effects and Gotchas

```python
def charge_customer(customer_id: str, amount_cents: int) -> ChargeResult:
    """
    Charge the customer's default payment method.

    Raises PaymentDeclinedError if the card is declined.
    Note: amount_cents must be > 50 (Stripe minimum charge).
    """
```

### §15.3 Include for Non-Obvious Returns

```python
def get_config(key: str) -> str | None:
    """
    Returns None if the key is missing — does NOT raise KeyError.
    Use get_config_or_raise() if you require the key to exist.
    """
```

### §15.4 Never Restate the Name

**NOT THIS:**
```python
def delete_user(user_id: int) -> None:
    """Delete a user by user ID."""
```

---

## §16 Python Language Rules

*(Ref: Google §2, FP2e)*

### §16.1 No Mutable Default Arguments

*(Ref: Google §2.12, FP2e §DataModel)*

Default arguments are evaluated once at module load time. Mutable defaults are shared across all calls.

**DO THIS:**
```python
def append_to(element, target=None):
    if target is None:
        target = []
    target.append(element)
    return target
```

**ALSO OK** — immutable defaults:
```python
def process_items(items: Sequence = ()): ...
```

**NOT THIS:**
```python
def append_to(element, target=[]):  # BUG: shared list across calls
    target.append(element)
    return target
```

**NOT THIS:**
```python
def connect(timeout=time.time()):  # BUG: evaluated at import time, not call time
    ...
```

### §16.2 Comprehension Complexity

*(Ref: Google §2.7)*

Comprehensions are allowed, but multiple `for` clauses or complex filter expressions are not. Optimize for readability, not conciseness.

**DO THIS:**
```python
result = [transform(x) for x in items if is_valid(x)]
```

**DO THIS** — use explicit loops for nested iteration:
```python
result = []
for x in range(10):
    for y in range(5):
        if x * y > 10:
            result.append((x, y))
```

**NOT THIS:**
```python
result = [(x, y) for x in range(10) for y in range(5) if x * y > 10]
```

**NOT THIS** — triple-nested comprehension:
```python
return ((x, y, z) for x in range(5) for y in range(5) if x != y for z in range(5) if y != z)
```

### §16.3 Use Default Iterators and Operators

*(Ref: Google §2.8, FP2e §DataModel)*

Use built-in iteration protocols directly. Don't call methods that duplicate what the protocol already provides.

**DO THIS:**
```python
for key in adict:
    ...
if obj in alist:
    ...
for line in afile:
    ...
for k, v in adict.items():
    ...
```

**NOT THIS:**
```python
for key in adict.keys():
    ...
for line in afile.readlines():
    ...
```

### §16.4 Use Implicit False

*(Ref: Google §2.14)*

Use Python's truthiness rules. Empty containers, `None`, `0`, and `""` are all falsy.

**DO THIS:**
```python
if not users:
    print("no users")

if foo is None:
    foo = default_value

if not name:
    raise ValueError("name must not be empty")
```

**NOT THIS:**
```python
if len(users) == 0:
    print("no users")

if foo == None:  # use `is None`, not `==`
    foo = default_value

if name == "":
    raise ValueError("name must not be empty")
```

**Exception** — when handling integers where `0` is a valid value, compare explicitly:
```python
if count is not None:  # don't use `if count:` — 0 would be falsy
    process(count)
```

### §16.5 String Formatting

*(Ref: Google §3.10)*

Use f-strings, `%` formatting, or `.format()`. Never use `+` for string formatting.

**DO THIS:**
```python
greeting = f"Hello, {name}! You have {count} messages."
```

**NOT THIS:**
```python
greeting = "Hello, " + name + "! You have " + str(count) + " messages."
```

**NOT THIS** — string concatenation in a loop (quadratic time):
```python
result = ""
for item in items:
    result += f"<li>{item}</li>"  # O(n²)
```

**DO THIS** — join for loop accumulation:
```python
result = "".join(f"<li>{item}</li>" for item in items)
```

### §16.6 Logging Format Strings

*(Ref: Google §3.10.1)*

Use `%`-style formatting in logging calls, not f-strings. Loggers can defer string interpolation and collect unexpanded patterns.

**DO THIS:**
```python
logger.info("Processing %d items for user %s", count, user_id)
```

**NOT THIS:**
```python
logger.info(f"Processing {count} items for user {user_id}")
```

### §16.7 No Assert for Validation

*(Ref: Google §2.4)*

Do not use `assert` for runtime validation. Asserts can be stripped with `python -O`. Use `raise` for preconditions.

**DO THIS:**
```python
def set_port(port: int) -> None:
    if port < 1024:
        raise ValueError(f"Port must be >= 1024, got {port}")
```

**NOT THIS:**
```python
def set_port(port: int) -> None:
    assert port >= 1024, "Port must be >= 1024"  # stripped by python -O
```

### §16.8 Resource Cleanup with Context Managers

*(Ref: Google §3.11, FP2e §ContextManagers)*

Always use `with` statements for files, sockets, database connections, and any resource that needs deterministic cleanup.

**DO THIS:**
```python
with open("data.txt") as f:
    for line in f:
        process(line)
```

**DO THIS** — for objects without native `with` support:
```python
import contextlib

with contextlib.closing(legacy_connection()) as conn:
    conn.execute(query)
```

**NOT THIS:**
```python
f = open("data.txt")
for line in f:
    process(line)
f.close()  # never reached if process() raises
```

### §16.9 Avoid Mutable Global State

*(Ref: Google §2.5)*

Module-level mutable state breaks encapsulation and makes testing difficult. Use module-level constants (UPPER_CASE) instead.

**DO THIS:**
```python
MAX_RETRIES = 3  # immutable constant — fine at module level


class Config:
    def __init__(self):
        self.retries = MAX_RETRIES
```

**NOT THIS:**
```python
config = {"retries": 3}  # mutable global — any module can modify it


def get_retries():
    return config["retries"]
```

### §16.10 Import Formatting

*(Ref: Google §3.13)*

Imports on separate lines, grouped by: stdlib, third-party, local. Sorted lexicographically within each group.

**DO THIS:**
```python
import os
import sys

import requests
import sqlalchemy

from myproject.core import models
from myproject.utils import helpers
```

**NOT THIS:**
```python
import os, sys
from myproject.core import models
import requests
```

### §16.11 Config & Prompt Externalization

*(Ref: Google §2.5, §D.5)*

All LLM prompts, model parameters, feature flags, and tunable thresholds MUST live in config files, Pydantic `BaseSettings`, or a dedicated prompt library — never as inline string literals in service or domain code. Short utility constants (e.g., `MAX_RETRIES = 3`, regex patterns, format strings under ~40 chars) are exempt.

A "prompt library" is a module or directory whose sole responsibility is exporting prompt templates, with no business logic. A `prompts/` directory with `.txt`, `.md`, or `.jinja2` files is sufficient.

**DO THIS** — externalize prompts and model params:
```python
class LLMSettings(BaseSettings):
    model: str = "claude-sonnet-4-20250514"
    temperature: float = 0.7
    max_tokens: int = 4096
    model_config = SettingsConfigDict(env_prefix="LLM_")


SYSTEM_PROMPT = Path("prompts/analyst.md").read_text()
```

**NOT THIS** — inline prompt strings and magic numbers:
```python
resp = client.messages.create(
    model="claude-sonnet-4-20250514",
    max_tokens=4096,
    temperature=0.7,
    system="You are a helpful analyst. Review the following data...",
    messages=[{"role": "user", "content": text}],
)
```

Rationale: prompt text is configuration, not code (12-Factor Agents principle). Externalizing it enables A/B testing, audit trails, and non-engineer prompt iteration without code deploys.

Cross-ref: §16.9 (no mutable global state — config classes are the approved alternative), §D.5 (`.env.example` as schema of truth), §4.10 (SDK Facade config pattern).

---

## §17 Doc-First Retry Contract

When an agent runs the same command twice and both attempts fail with non-zero exit, the **third attempt without new information has empirically near-zero probability of success**. This is the most common production-agent failure mode in the 2026 literature ([PIVOT arxiv 2605.11225](https://arxiv.org/html/2605.11225v1), [TrueFoundry production data](https://www.truefoundry.com/blog/rate-limiting-ai-agents-preventing-llm-api-exhaustion), [Stanford AgentDebug Oct 2025](https://www.facebook.com/0xSojalSec/posts/1354760749511658/)) — known as the **retry loop pathology**. The root cause is that the same context that produced the failing command produces the next attempt; without a forced strategy pivot, every retry samples from the same distribution that just failed.

### §17.1 The contract

After N failures of the same command prefix (rolling 30-min window), the agent must consult external documentation BEFORE the next attempt:

| Failure count | Required action |
|---|---|
| 0–1 | Allow silently — noise tolerance for transients (network, lock, timeout) |
| **2 — Pivot signal** | NUDGE the agent: recommend Context7 → Tavily → playwright-cli, but allow the retry |
| **3–4 — Loop pathology** | BLOCK the retry — consult docs first; pivot to a different command/strategy where appropriate |
| **≥5 — Stagnation** | HARD ESCALATE — surface the full failure log to the user; manual intervention required |

Empirical basis for the 2/3/5 thresholds: Princeton multi-agent orchestration (retry cap 2–3), Reflexion + SurePrompts (k=3 or k=5 mandatory), Fast.io (3–5 retries), [CRITICTOOL EMNLP 2025](https://aclanthology.org/2025.emnlp-main.1355.pdf) weights `skip/finish` at 0.45 vs `retry` at 0.05 — pivoting is **9× more valuable** than persisting.

### §17.2 Retrieval priority (when the contract fires)

Use the right tool for the source — not strict-sequential:

1. **Context7** (`mcp__context7__resolve-library-id` → `__query-docs`) — FIRST for any documented library/framework/SDK. Version-specific, official, no rate-limit cost.
2. **Tavily** (`mcp__tavily-mcp__tavily_search`, `search_depth=advanced`) — SECOND for blog posts, RFCs, security advisories, ecosystem-consensus threads, error-message context.
3. **playwright-cli** (Bash `playwright-cli open <url> ; snapshot ; close`) — THIRD for JS-gated, auth-walled, SPA pages Tavily cannot crawl.

This priority order matches the Researcher persona's retrieval protocol (see `~/.claude/code-review/personas/researcher.md`).

### §17.3 Pivot, don't persist

After consulting docs, the agent has two paths:

- **(a) Retry with corrected command** — when the doc reveals a typo, wrong flag, missing dependency, etc.
- **(b) PIVOT to a different command or strategy** — when the doc reveals the approach itself is wrong (deprecated API, wrong tool for the job, missing prerequisite).

[Path (b) is often the right answer.](https://arxiv.org/html/2605.11225v1) The retry-loop pathology is precisely the absence of (b); the agent keeps trying minor variants of (a). Reflexion guidance ([SurePrompts 2026](https://sureprompts.com/blog/reflexion-prompting-guide)): *"More attempts with the same model on an unsolvable task is just more cost. Fail fast, escalate cleanly."*

### §17.4 Mechanical enforcement

This contract is enforced (not just documented) via a Claude Code `PreToolUse:Bash` + `PostToolUseFailure:Bash` hook pair: `scripts/hooks/failure-tracker.py` in this repo, deployed to `~/.claude/scripts/hooks/failure-tracker.py` by `scripts/install.sh`. To activate it in a target repo, copy the contents of `~/.claude/scripts/hooks/settings.example.json` into that repo's `.claude/settings.json` (per-project, recommended) or into `~/.claude/settings.json` (global). The hook is opt-in to keep blast radius small.

Reviewer agents (Phase 2 planning, Phase 2.N standards-validator) should flag retry-loop pathology when reviewing implementation traces: 3+ commits in close succession that read like "fix typo / fix flag / fix flag / actually look up the docs" indicate the contract was needed but not enforced. Cite `§17` and recommend enabling the hook.

---

## §18 Session Persistence Contract

The `/code-review` → `/code-review-implement` boundary is two separate Claude Code sessions sharing state through the review-context MCP server's on-disk blackboard. Phase artifacts (synthesis, verified plan, per-unit diffs/tests/commits) only survive that boundary if `mcp__review-context__review_save_session` flushes them to disk. **A run that skips the post-Phase-4 save silently loses everything but the Phase 1 `save_session` payload** — the implementer's verifier then has nothing to ground-truth against, and the user discovers the failure mode only when `/code-review-implement` aborts.

### §18.1 The contract

| Boundary | Required action | Enforcement |
|---|---|---|
| **/code-review Phase 4** | After Phase 4 synthesis, the orchestrator MUST store `phase4/synthesis`, `phase4/handoff` (typed), `meta/verification`, AND `prepared_context_packages.{planning,debate,synthesis}` to the blackboard, then call `review_save_session(session_id)` | Phase 4.5 storage compliance gate + Stop-hook (`scripts/hooks/session-shepherd.py` `_on_stop` at L213–L240) emits `{decision:"block", reason:...}` when the session is dirty at turn end |
| **/code-review-implement Phase 0** | The orchestrator MUST call `review_resume_session` BEFORE reading any parent artifacts. The implement session ID is `implement-<parent_session_id>` (prefix-chained for `review_list_sessions` discoverability) | Phase 0 step 3 |
| **/code-review-implement Final Summary** | After the per-unit loop ends, the orchestrator MUST call `review_save_session(implement-<parent_session_id>)` exactly once. This persists the verified plan, per-unit diffs, per-unit test logs, per-unit commit SHAs, and run metadata | Final summary step 3 + same Stop hook |
| **Any session that calls `review_store_artifact`** | The session is `dirty` until the matching `review_save_session` lands. The Stop hook treats turn-end with `dirty=True` as a §18 violation | `session-shepherd.py` `_on_post_tool_use` L243–L276 tracks the dirty bit on every `review_store_artifact` / `review_save_session` / `review_clear_artifacts` |

### §18.2 Artifact key conventions

All review-context artifact keys are lowercase `snake_case` and follow the pattern `<phase>/<purpose>`:

| Pattern | Examples | Phase |
|---|---|---|
| `context/<scope>` | `context/full`, `context/slim`, `context/standards` | Phase 1 retrieval |
| `phase2/<agent>_plan` | `phase2/claude_plan`, `phase2/implementer_plan` | Phase 2 planning |
| `phase3/normalized_deltas`, `phase3/digest/<agent>`, `phase3/<agent>_debate` | — | Phase 3 debate |
| `phase4/synthesis`, `phase4/handoff`, `meta/verification` | — | Phase 4 synthesis |
| `prepared_context_packages/<scope>` | `prepared_context_packages/planning`, `prepared_context_packages/debate`, `prepared_context_packages/synthesis` | Phase 1 retrieval (board bundle) |
| `phase1/verified_plan` (implement) | typed JSON from the verifier agent | Implement Phase 1 |
| `phase2/unit_<N>_diff` (implement) | per-unit diff capture | Implement Phase 2.N |
| `phase2_5/unit_<N>_validator` (implement) | standards-validator verdict | Implement Phase 2.N.5 |
| `phase3/unit_<N>_test_log` (implement) | per-unit test log | Implement Phase 3.N |
| `phase4/unit_<N>_commit_sha` (implement) | per-unit commit SHA | Implement Phase 4.N |
| `metadata/parent_session` (implement) | run metadata | Implement Phase 0 |

Departures from this convention (e.g., a flat `synthesis` key, a camelCase `phaseFourHandoff`) are §10.2 No Orphaned Code violations — every consumer in `/code-review-implement` reads by exact key, so a mis-named producer leaves the consumer reading `null`.

### §18.3 Session ID chain

The implement session ID is always `implement-<parent_session_id>` — exact prefix concatenation. This:
1. Makes the parent ↔ implement relationship discoverable via `review_list_sessions` prefix matching.
2. Lets the orchestrator detect re-runs (`implement-<parent>` already exists → user re-running on a completed parent).
3. Allows post-hoc tooling (cross-mode comparison harness `scripts/compare_cro_vs_cr.sh`, audit scripts) to walk the chain without consulting an index.

Custom session IDs (passed via `--session-id` if added) must preserve this prefix rule. A bare custom ID for the implement session breaks tooling.

### §18.4 `phase4/handoff` schema (v1.0)

The free-text `phase4/synthesis` markdown is the human-readable contract; `phase4/handoff` is the machine-readable contract that `/code-review-implement` parses. Both are emitted in Phase 4 — `phase4/synthesis` for back-compat with renderers and `meta/verification` callers, `phase4/handoff` for the verifier.

```json
{
  "schema_version": "1.0",
  "parent_session_id": "<hex>",
  "produced_at": "<ISO-8601 UTC>",
  "executive_summary_label": "straightforward implementation | moderate complexity with clear path | significant complexity requiring careful sequencing | high risk — recommend phased rollout",
  "synthesis_markdown_ref": "phase4/synthesis",
  "code_changes": [
    {
      "id": "step-<N>",
      "path": "relative/path",
      "action": "create | modify | delete",
      "summary": "≤200 char description",
      "advocated_by": ["claude" | "implementer" | "augment" | "researcher" | "consensus"],
      "risk_level": "low | medium | high",
      "depends_on": ["step-X", "step-Y"]
    }
  ],
  "testing_requirements": ["string", "..."],
  "risks": [
    {"risk": "string", "likelihood": "low|medium|high", "impact": "low|medium|high", "mitigation": "string"}
  ],
  "open_questions": ["string", "..."],
  "phase_summary": {
    "expected_agents": ["claude","implementer","augment","researcher"],
    "produced_plans":  ["..."],
    "produced_debates": ["..."],
    "dropped_slots":   []
  }
}
```

Field invariants:
- `schema_version` is a string literal `"1.0"` (not a number; reserved for SemVer bumps).
- `code_changes[].action` ∈ {`"create"`, `"modify"`, `"delete"`}. The verifier maps these 1:1 onto `actionable_units[].type` (`create_file` / `modify_file` / `delete_file`).
- `code_changes[].depends_on` references other `code_changes[].id` values within the same handoff. Cycles are a hard error — the verifier's topological sort will fail and abort `/code-review-implement` Phase 1.
- `executive_summary_label` is one of four exact strings. The verifier uses this to size the per-unit risk envelope.
- Empty arrays are valid; null is NOT (use `[]`).

### §18.5 Mechanical enforcement

This contract is enforced (not just documented) via the Phase 4.5 storage compliance gate in `commands/code-review.md` AND the `Stop` + `PostToolUse` matchers in `scripts/hooks/session-shepherd.py`:

- **Phase 4.5 gate**: `review_read_artifact` inventory → repair any missing key → re-verify → `review_save_session`. Failure to complete this gate is a §18 violation; the harness flags the trial as a compliance failure.
- **Stop hook** (`session-shepherd.py` `_on_stop`, L213–L240): if a session has called `review_store_artifact` since the last `review_save_session` and the user/agent stops the turn, the hook returns `{decision:"block", reason:...}` to prompt the missing save. The hook honors the `stop_hook_active` reentry guard (L219) — never blocks twice in a single Stop cycle.
- **PostToolUse hook** (`session-shepherd.py` `_on_post_tool_use`, L243–L276): tracks the dirty bit on `review_save_session` (clears) / `review_store_artifact` (sets) / `review_clear_artifacts` (clears — explicit user-driven transition).

Reviewer agents should flag any new orchestrator path that stores artifacts without a matching `review_save_session` in the same turn — cite `§18.1` and `§18.5`.

### §18.6 Phase-aware shepherd contract (cross-phase + follow-up)

§18.5 governs end-of-session save discipline. §18.6 extends the shepherd into the phase-boundary and follow-up-query domains, layered NON-overlappingly with §18.5 per the anti-doubling rule:

- **SubagentStop observer** (`session-shepherd.py` `_on_subagent_stop`): fires on every sub-agent termination, honors the `stop_hook_active` reentry guard the same way `_on_stop` does, and emits `additionalContext` (NOT `decision:'block'`) when the session record has both `dirty=True` AND `phase_observed=True`. Per-(session_id, phase_counter) LRU ring buffer (cap 64) at `.claude/.shepherd/dedupe/<session_id>.json` deduplicates the 4-wide parallel emission from Phase 2/3 fan-out. `decision:'block'` is reserved for the three-conjunct predicate (artifact-name pattern match AND manifest missing AND `stop_hook_active` false); the predicate inputs are not carried by the event today, so block does not fire — `additionalContext` is the operative enforcement.

- **Phase-marker tools** (`TOOL_REVIEW_PREPARE_BOARD`, `TOOL_REVIEW_NORMALIZE_PLANS`, `TOOL_REVIEW_BUILD_DIGESTS`): PostToolUse for any of these flips `record.phase_observed=True` and appends `{tool, ts}` to `record.phase_history` (bounded FIFO at `PHASE_HISTORY_CAP=50`). These are the canonical signals that a `/code-review` orchestrator has crossed a phase boundary.

- **Resume-required lifecycle**: `review_save_session` PostToolUse sets `record.resume_required=True`, `record.last_sid=<sid>`, `record.last_saved_phase=len(phase_history)`. The next `UserPromptSubmit` (in the not-dirty branch) emits a `RESUME-REQUIRED` `additionalContext` hint pointing at `review_resume_session(last_sid)`. Cleared by `review_resume_session` PostToolUse OR by `RESUME_REQUIRED_TTL_S=3600` (1h) since `last_save_ts`. The flag is the §18.6 contract input for the `commands/code-review*.md` "Follow-up Protocol" subsection — the workflow MUST honor it on every post-Phase-4 user query.

- **Additive schema policy**: new shepherd state fields are added to `_empty_session_record()` and read via `record.get(field, default)`. `SCHEMA_VERSION` stays `"1"` indefinitely. A version bump is reserved for non-additive changes (renames, type changes, semantic shifts) that require explicit migration code. Tests MUST include a v1-fixture load assertion to catch accidental KeyError regressions on legacy state files.

- **Stale Artifact Check at Phase 2.N.0** (`commands/code-review-implement.md`): workflow-layer half of §18.6. Before every Phase 2.N implementer agent, the orchestrator calls `review_resume_session(parent_sid)` + `review_read_artifact(["phase4/handoff", "meta/manifest"])` + targeted `codebase-retrieval` for the unit's path. Per-key mtime/hash diff vs Phase 0 snapshot; refresh ONLY the drifted key under `meta/unit_state/<unit_id>`. Whole-bundle re-sync is out of scope per §4. Gated by `SHEPHERD_STALE_CHECK` env var (default `on`) and `meta/phase_skip_acknowledged` sentinel for per-unit opt-out.

- **Insufficient-Context Fallback** (`code-review/prompts/phase-broker.md`): strict no-infer contract for follow-up queries. When `review_read_artifact` cannot answer, spawn 3 parallel `general-purpose` retriever agents (Context7 → `tavily_search`/`tavily_extract` → `playwright-cli` per §17.2 priority) plus 1 synthesis agent. Beta-Binomial stability cap at 4 total external calls per swarm — one round, not iterative. **Tavily allowlist: `tavily_search`, `tavily_extract` only.** `tavily_map`, `tavily_crawl`, `tavily_research` are FORBIDDEN per §17 — spawn guard rejects them at attempt time. Internal-only questions with empty artifacts get an honest "no record" reply, never training-data inference.

- **Anti-doubling matrix**: §18.5 covers turn-end save discipline (Stop hook + Phase 4.5 storage gate). §18.6 covers phase-boundary observation (SubagentStop), follow-up resume (UserPromptSubmit hint), and per-unit drift (Phase 2.N.0). Each invariant has exactly one enforcement layer. Reviewers MUST flag any new code that duplicates these concerns across layers.

Reviewer agents should flag missing `Session: <session_id>` machine-greppable line in `/code-review*` Phase 4 output, missing Follow-up Protocol subsection in any of the four orchestrator command files, or any new `/code-review-implement` path that mutates code without a preceding Phase 2.N.0 Stale Artifact Check (when `SHEPHERD_STALE_CHECK!=off`).

---

# Annex §A — TypeScript

> **Applies to:** `.ts`, `.tsx`, `.mts`, `.cts` source files in this and any other TS repository.
> **Inherits:** §1, §2, §4 (Scope & Change Discipline), §5 (Comments), §6 (Naming concepts), §8 (Testing concepts), §9 (Deps), §10 (Multi-Agent), §11 (Generated Assets).
> **Overrides:** §3 examples, §7 Type Hints Policy (TS inverts the Python default), §13 examples, §14 (Python-only).
> **Authoritative external references:** TypeScript Handbook (typescriptlang.org/docs), Next.js 16 documentation, Zod docs. Where those conflict with this annex, **this annex wins**.

## §A.1 `tsconfig.json` is non-negotiable

The following compiler flags are required in every TS package's `tsconfig.json` (or extended via `tsconfig.base.json`):

```jsonc
{
  "compilerOptions": {
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "noImplicitOverride": true,
    "exactOptionalPropertyTypes": true,
    "noFallthroughCasesInSwitch": true,
    "noImplicitReturns": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "isolatedModules": true,
    "esModuleInterop": true,
    "skipLibCheck": false,
    "verbatimModuleSyntax": true
  }
}
```

Rationale: `strict` is the floor; `noUncheckedIndexedAccess` is what makes `array[i]` return `T | undefined` and prevents the single most common TS runtime bug (indexing past array length). `exactOptionalPropertyTypes` distinguishes `{ x?: number }` from `{ x: number | undefined }` — material for Zod schemas and RSC props.

**Disabling any of these requires a comment on the line citing a specific upstream issue.** No silent loosening.

## §A.2 No `any`, no `as` casts outside validated I/O boundaries

`any` is forbidden in source. `unknown` is the correct type for parsed-but-unvalidated input — narrow it with a Zod schema or a user-defined type guard, never with `as`.

**DO THIS** — narrow `unknown` via Zod at the I/O boundary:
```ts
const body: unknown = await request.json();
const parsed = CreateBidSchema.parse(body);   // ZodError on shape mismatch
// `parsed` is now strongly typed; rest of the handler uses it directly
```

**NOT THIS** — `as` cast on untrusted input:
```ts
const body = await request.json() as CreateBidInput;  // lies to the compiler
```

`as` is permitted only in three places, each requiring an inline comment naming the reason:
1. `as const` for literal-type widening prevention.
2. Casting a discriminated-union narrowed value where TS cannot prove exhaustiveness (rare).
3. DOM/Node interop where the type definitions are known-wrong (e.g., `HTMLElement` → `HTMLInputElement` after a `tagName` check).

`@ts-ignore` and `@ts-expect-error` require a comment citing a bug-tracker URL.

## §A.3 Zod-first I/O at every external boundary

Every input crossing into the application (HTTP body, query params, env vars, LLM responses, DB rows) is parsed by a Zod schema **before** any business logic sees it. Schemas live in `schemas/` and are the single source of truth for the shape of domain data.

**DO THIS** — parse at the boundary, trust afterward:
```ts
// services/onboarding-construction.ts
const result = await anthropic.messages.create({ ... });
const tool = result.content.find(b => b.type === "tool_use");
if (!tool) throw new MissingToolUseError();
const extracted = ProjectContextSchema.parse(tool.input);  // boundary
// `extracted` is typed and validated — pass freely to downstream services
```

**NOT THIS** — trust the SDK's declared types:
```ts
const extracted = tool.input as ProjectContextInput;   // unvalidated
await db.insert(...);                                  // garbage in, garbage out
```

Cross-ref: §A.2 (`as` is the symptom of a missing Zod parse).

## §A.4 Discriminated unions over class hierarchies

For polymorphic domain data, use a discriminated union with a literal-string tag. This is the TS analog of Python's `match` on a dataclass type and serializes cleanly to JSON for LLM tool-use and DB persistence.

**DO THIS** — tagged union, exhaustive narrowing:
```ts
type ConstructionTask = { archetype: "ConstructionTask"; id: string; ... };
type Material        = { archetype: "Material";         id: string; ... };
type Archetype = ConstructionTask | Material | Resource | CostSource | ProjectContext;

function score(a: Archetype): number {
  switch (a.archetype) {
    case "ConstructionTask": return scoreTask(a);   // a is narrowed
    case "Material":         return scoreMaterial(a);
    case "Resource":         return scoreResource(a);
    case "CostSource":       return scoreCostSource(a);
    case "ProjectContext":   return scoreProjectContext(a);
    default: {
      const _exhaustive: never = a;                 // compile error if a variant is missed
      throw new Error(`Unhandled archetype: ${JSON.stringify(_exhaustive)}`);
    }
  }
}
```

**NOT THIS** — class hierarchy with abstract method:
```ts
abstract class Archetype { abstract score(): number; }
class ConstructionTask extends Archetype { ... }   // verbose, doesn't survive JSON round-trip
```

This pattern is already in use at `schemas/construction.ts` (`ArchetypeSchema`). New polymorphic domains must follow it.

## §A.5 `type` vs `interface`, `Readonly`, `as const`

- **`type`** for shapes that will not be extended (90% of cases — props, return types, domain records).
- **`interface`** only when you specifically need declaration merging (rare; mostly for augmenting third-party types).
- **`Readonly<T>`** on props and on any returned record that callers must not mutate. RSC props are conceptually `Readonly`.
- **`as const`** on literal arrays/objects used as configuration tables (e.g., `SCORING_STRATEGIES`) to lock in literal types and prevent widening.

```ts
export const SCORING_WEIGHTS = {
  structured: 0.4,
  semantic:   0.4,
  economic:   0.2,
} as const;            // type is { readonly structured: 0.4; readonly semantic: 0.4; readonly economic: 0.2 }
```

## §A.6 Async generators for streaming pipelines

Use `async function*` for any pipeline that processes one item at a time and must not buffer the full input into memory. This is the TS equivalent of §14.5 (generators over lists).

**DO THIS** — affirms the existing `lib/pdf/convert.ts` pattern:
```ts
export async function* pdfToPngStream(
  pdfBytes: Uint8Array,
  opts: ConvertOptions,
): AsyncGenerator<PdfPageImage, void, undefined> {
  const doc = await pdfjs.getDocument({ data: pdfBytes }).promise;
  for (let pageNum = 1; pageNum <= doc.numPages; pageNum++) {
    const page = await doc.getPage(pageNum);
    yield await renderPage(page, opts);   // one page in memory at a time
  }
}
```

**NOT THIS** — eager `Promise.all` over all pages:
```ts
const pages = await Promise.all(
  range(1, numPages + 1).map(n => renderPage(doc, n))   // OOM on a 50-page PDF
);
```

## §A.7 RSC vs Client Components — boundaries are sacred

- Files default to **React Server Components** (RSC). RSCs may import server-only modules (`fs`, DB clients, secrets) and call them at render time.
- Files containing the `"use client"` pragma are **Client Components**. They may NOT import server-only modules. They run in the browser; their props serialize across the boundary.
- Convention: client components are named `<Name>.client.tsx`; route-private components live in `app/<route>/_components/`.
- Server Actions are exported from `actions.ts` files next to their consumer with the `"use server"` pragma.

**Forbidden in RSC files:**
- `"use client"` pragma (defeats the purpose; if needed, split into two files).
- `useState`, `useEffect`, `useRef`, `onClick`, `onChange` — all client-only.

**Forbidden in Client Components:**
- Direct DB client imports (`@supabase/supabase-js` server client, Drizzle, Prisma).
- Reading `process.env.SECRET_*` — only `NEXT_PUBLIC_*` is allowed.
- File-system or Node built-ins (`fs`, `crypto.randomBytes` — use Web Crypto).

## §A.8 Server Actions: validation, CSRF, no PII in args

Every Server Action handles untrusted input. Apply this template:

```ts
"use server";
import { z } from "zod";
import { getOwnerId } from "@/lib/auth";

const EstimateInputSchema = z.object({
  projectId: z.string().uuid(),
  tier: z.enum(["budget", "standard", "premium"]),
});

export async function generateEstimate(formData: FormData) {
  const ownerId = await getOwnerId();                          // 1. auth FIRST
  const parsed = EstimateInputSchema.parse({                   // 2. validate input
    projectId: formData.get("projectId"),
    tier: formData.get("tier"),
  });
  // 3. authorization: scope to ownerId via RLS or explicit WHERE owner_id = $1
  // 4. business logic
}
```

Never accept domain primitives (email, ID) as positional arguments — wrap them in a parsed object. Never log the entire `formData`; field names and counts only.

## §A.9 No barrel files in hot paths

`index.ts` re-export barrels (`export * from "./foo"`) defeat tree-shaking, slow down `tsc`, and amplify circular-import risk. Import directly from the defining module.

**DO THIS:**
```ts
import { scoreTask } from "@/services/scoring-construction";
```

**NOT THIS:**
```ts
import { scoreTask } from "@/services";        // pulls in everything `services/index.ts` re-exports
```

Exception: A barrel is allowed at the public boundary of a published npm package, where the barrel IS the public API surface.

## §A.10 Exhaustive `switch` via `never`

Every `switch` over a discriminated union ends with a `default` branch that assigns the narrowed value to `never`. This guarantees a compile-time error when a new variant is added but a handler is forgotten — replacing Python's `match` exhaustiveness check.

See the worked example in §A.4. Lint rule: `@typescript-eslint/switch-exhaustiveness-check: error`.

## §A.11 Forbidden patterns

| Pattern | Reason | Alternative |
|---|---|---|
| `enum` | Generates runtime objects, awkward to serialize, two TS enums with the same shape aren't compatible | `as const` literal union: `type Tier = "budget" \| "standard" \| "premium"` |
| `namespace` | Pre-ES-modules; conflicts with module resolution | ES modules (`import` / `export`) |
| `Function` type | Lies about callability; accepts anything callable | Explicit `(...args: A) => R` signature |
| `Object` type | Equivalent to `{}` (accepts any non-nullish); meaningless | `Record<string, unknown>` or a named type |
| `// @ts-ignore` (no comment) | Silently disables type checking | `// @ts-expect-error <issue-url> — <reason>` |
| Default exports for non-component values | Worse rename refactoring, harder tree-shaking | Named exports |
| `void` return on async business logic | Hides errors; caller cannot await failures | `Promise<Result<T, E>>` or `Promise<T>` that throws typed errors |
| Mutable module-level `let` | Hidden global state | Module-level `const` + factory functions |
| `Singleton` (class-level) | Hidden global state; untestable; module system already provides instance caching (§16.9) | Module-scoped `const` instance + factory function, injected via §4.9 |

## §A.12 Mechanical Enforcement

The following ESLint rules implement §A.1–§A.11. They are required in every TS repo's flat config (`eslint.config.mjs`):

```jsonc
{
  // §A.2 No any, no unsafe casts
  "@typescript-eslint/no-explicit-any": "error",
  "@typescript-eslint/no-unsafe-assignment": "error",
  "@typescript-eslint/no-unsafe-call": "error",
  "@typescript-eslint/no-unsafe-member-access": "error",
  "@typescript-eslint/no-unsafe-return": "error",
  "@typescript-eslint/consistent-type-assertions": ["error", { "assertionStyle": "never" }],

  // §A.10 Exhaustive switch
  "@typescript-eslint/switch-exhaustiveness-check": "error",

  // §A.11 Forbidden patterns
  "@typescript-eslint/no-namespace": "error",
  "no-restricted-syntax": ["error",
    { "selector": "TSEnumDeclaration", "message": "Use 'as const' literal unions instead of enum (§A.11)" }
  ],
  "@typescript-eslint/ban-types": ["error", {
    "types": {
      "Function": "Use an explicit (...args) => R signature (§A.11)",
      "Object":   "Use Record<string, unknown> or a named type (§A.11)"
    }
  }],
  "import/no-default-export": ["error", { "ignore": ["**/app/**/page.tsx", "**/app/**/layout.tsx", "**/middleware.ts"] }],
  "@typescript-eslint/ban-ts-comment": ["error", {
    "ts-ignore": true,
    "ts-expect-error": "allow-with-description",
    "minimumDescriptionLength": 10
  }]
}
```

CI gate: `tsc --noEmit` AND `eslint .` must both pass before any PR merges. Type errors and lint errors block the merge — they are not warnings.

## §A.13 TypeScript Design Patterns

*(Extends §A.4, §A.11)*

The following patterns are recommended for TypeScript codebases. They map to the Python patterns in §14 and the SOLID principles in §4.7–§4.9.

| Pattern | When to Use | TS Mechanism |
|---|---|---|
| Facade | Wrapping third-party SDKs (§4.10) | Class or module with a narrow public API; re-export only domain types |
| Observer | Event-driven decoupling (form state, real-time updates) | Typed `EventEmitter` with a discriminated-union event map, or RxJS `Subject<T>` |
| Strategy | Swappable algorithms (scoring, formatting, validation) | Function parameter `(input: I) => O`; upgrade to interface only when state is needed |
| Template Method | Shared workflow skeleton with varying steps | `abstract class` in service/infrastructure layers only (§14.11) |
| Abstract Factory | Object families that vary together (themed UI, provider adapters) | Factory function returning a discriminated union (§A.4), not `new` |

Abstraction ladder for TypeScript: domain data uses discriminated unions per §A.4 — never abstract classes. Service/infrastructure layers may use `abstract class` when template-method logic is needed. The ladder: `type` alias > `interface` > `abstract class`. `class extends ConcreteClass` is a code smell in TS service code.

**DO THIS** — Strategy as a function parameter:
```ts
type ScoringStrategy = (item: Archetype) => number;

function rankItems(items: readonly Archetype[], strategy: ScoringStrategy): Archetype[] {
  return [...items].sort((a, b) => strategy(b) - strategy(a));
}
```

**NOT THIS** — class-based Strategy with inheritance:
```ts
abstract class ScoringStrategy {
  abstract score(item: Archetype): number;
}
class WeightedScorer extends ScoringStrategy { ... }  // unnecessary class hierarchy
```

**NOT THIS** — Singleton with hidden global state:
```ts
class ConfigManager {
  private static instance: ConfigManager;
  static getInstance(): ConfigManager {              // untestable, hidden dependency
    if (!ConfigManager.instance) ConfigManager.instance = new ConfigManager();
    return ConfigManager.instance;
  }
}
```

Cross-ref: §4.10 (SDK Facade), §4.9 (dependency inversion), §14.11 (abstraction ladder), §A.4 (discriminated unions), §A.11 (forbidden patterns — Singleton row).

---

# Annex §B — SQL / Postgres

> **Applies to:** `.sql` files (migrations, views, functions, seeds) targeting Postgres 15+, including Supabase deployments.
> **Inherits:** §1, §2, §4 (Scope), §5 (Comments), §9 (Deps — schema changes ARE dependencies), §10 (Multi-Agent), §11 (Generated Assets).
> **Authoritative external references:** PostgreSQL docs, Supabase docs, pgvector docs. Where those conflict, **this annex wins**.

## §B.1 Migrations are append-only

Once a migration is committed to `main` (or the production database has run it), it MUST NOT be edited. Schema changes go in a new migration file. The migration log is part of the audit trail.

**DO THIS** — additive migration:
```sql
-- supabase/migrations/010_add_warranty_years_to_materials.sql
alter table materials
  add column warranty_years numeric(4,1);
comment on column materials.warranty_years
  is 'Manufacturer warranty in years; surfaced in BidLineItem.explanation.';
```

**NOT THIS** — editing migration 008 to add the column there.

Naming convention: `NNN_<verb>_<noun>.sql` where `NNN` is monotonically increasing, zero-padded to 3 digits.

## §B.2 Reversibility

Every migration is reversible by default. Either:
- The migration is trivially reversible by inspection (`alter table … add column …` ↔ `drop column`), OR
- The migration includes a `-- DOWN` section in a comment block at the bottom showing the inverse operations.

If reversal is impossible (e.g., a destructive backfill that loses information), the migration MUST open with an explicit header:
```sql
-- IRREVERSIBLE: this migration drops the legacy `cost_per_sqft` column
-- after backfilling `cost_per_unit`. Restoring requires the pre-migration
-- backup. Approved by <user> on <date>. See issue #<n>.
```

No silent destructive changes.

## §B.3 RLS enabled from migration 1

Every table that holds user-attributable data has `enable row level security` set in the same migration that creates it, with at least one policy (even a placeholder `using (auth.role() = 'authenticated')`). No "we'll add RLS later" — that future never comes.

**DO THIS:**
```sql
create table projects (
  id          uuid primary key default gen_random_uuid(),
  owner_id    uuid not null references auth.users(id),
  name        text not null,
  created_at  timestamptz not null default now()
);
alter table projects enable row level security;

create policy "owners read own projects"  on projects for select using (owner_id = auth.uid());
create policy "owners write own projects" on projects for all    using (owner_id = auth.uid()) with check (owner_id = auth.uid());
```

**NOT THIS** — table created without RLS, with a TODO to add it later.

System tables that are intentionally world-readable (e.g., RSMeans fixture data) must include a comment explaining why RLS is disabled.

## §B.4 Naming

- **Tables**: plural, `snake_case` (`projects`, `bid_line_items`, `cost_sources`).
- **Columns**: singular, `snake_case`. Foreign keys end in `_id`. Timestamps end in `_at` (`created_at`, `valid_until` is acceptable as a domain noun). Booleans are predicates (`is_active`, `has_warranty`), not negations (`not_disabled`).
- **Enums**: singular noun, `snake_case` (`cost_source_confidence_tier`).
- **Indexes**: `idx_<table>_<columns>` for B-tree, `hnsw_<table>_<column>` for vector, `uniq_<table>_<columns>` for unique constraints.
- **Functions**: verb-first, `snake_case` (`match_construction_tasks`, not `construction_task_matcher`).

## §B.5 Enums for closed sets

For domain values with a fixed set of allowed members (archetypes, tiers, regions, statuses), use a Postgres `enum` type. This mirrors §14.4 (dataclasses for structured state) and gives compile-time-ish safety.

```sql
create type cost_source_confidence_tier as enum ('primary', 'derived', 'estimated');

alter table cost_sources
  add column confidence_tier cost_source_confidence_tier not null default 'estimated';
```

Adding an enum variant requires `alter type … add value …` in a new migration. Removing a variant is irreversible (§B.2).

## §B.6 Index discipline

- **B-tree** on every foreign-key column unless the FK is rarely queried (`explain analyze` shows seq-scan acceptable).
- **B-tree** on columns used in `order by` clauses of common queries.
- **Partial indexes** for filtered queries: `create index … where status = 'active'`.
- **HNSW** for vector similarity. Required parameters with rationale comment:
  ```sql
  create index hnsw_construction_tasks_embedding
    on construction_tasks using hnsw (embedding vector_cosine_ops)
    with (m = 16, ef_construction = 64);
  -- m=16, ef_construction=64: pgvector defaults; adequate for <100k rows.
  -- Bump to m=24, ef_construction=200 when the catalog exceeds 1M rows.
  ```
- **Never** `create index` without a `comment on index` if it deviates from defaults.
- Composite index column order matters: most-selective column first.

## §B.7 Primary keys

- Prefer `generated always as identity` (bigint) for internal tables with no external key dependency.
- Use `uuid` with `gen_random_uuid()` default when:
  - The ID is exposed in URLs or API responses (enumeration prevention).
  - Writes are distributed (multiple producers minting IDs).
  - Audit logging requires globally unique values.
- UUIDv7 (`gen_uuid_v7()` via pgvector or custom function) is preferred over v4 when ordering matters for index locality.
- Never use natural keys (email, slug) as primary keys; they change.

## §B.8 Types

- **`text`** not `varchar(n)` unless the length is a domain constraint (`varchar(3)` for ISO currency codes is fine; `varchar(255)` is cargo-culted MySQL).
- **`timestamptz`** always. Never `timestamp` (no timezone — silently corrupts data across UTC offsets).
- **`numeric(precision, scale)`** for money. Never `float` or `double precision` for currency.
- **`jsonb`** not `json` (binary, indexable, deduplicated).
- **`date`** when there is no time component (e.g., `price_effective_date`).
- **Domain types** (`create domain Currency as varchar(3) check (...)`) for primitives that have validation rules — preferable to constraints on every column.

## §B.9 Functions and stored procedures

- Prefer **`language sql`** over `plpgsql` when the function is a single statement (lets the planner inline it).
- Use **`plpgsql`** when you need control flow, exception handling, or row-by-row processing.
- Every function declares its **volatility**: `immutable` (pure of inputs), `stable` (pure within a statement), or `volatile` (default; mutates or reads non-table state).
- Every function declares its **security**: `security invoker` (default; runs as caller) or `security definer` (runs as function owner — requires `set search_path = ''` and a comment explaining the privilege escalation).
- Hybrid-search RRF functions (the four `match_*` functions in `supabase/migrations/007*`) are the reference pattern: `language sql stable parallel safe`.

**DO THIS:**
```sql
create or replace function match_construction_tasks(
  query_embedding vector(1024),
  match_count int default 10
)
returns table (id uuid, similarity float)
language sql stable parallel safe
as $$
  select id, 1 - (embedding <=> query_embedding) as similarity
  from construction_tasks
  order by embedding <=> query_embedding
  limit match_count;
$$;
```

## §B.10 Error handling

- Raise typed Postgres errors with `errcode` from the SQLSTATE table: `raise exception 'message' using errcode = 'P0001';`.
- Never use `raise notice` or `raise warning` for control flow — only for diagnostic logging.
- Constraint violations (CHECK, NOT NULL, FK, UNIQUE) are the preferred error surface for data integrity. Let Postgres raise — don't write defensive `plpgsql` to pre-check.

**DO THIS:**
```sql
alter table bid_line_items
  add constraint match_score_range check (match_score >= 0 and match_score <= 1);
-- Insert with match_score = 1.5 → Postgres raises 23514 (check_violation) automatically.
```

## §B.11 Hybrid search and RRF discipline

The RRF (Reciprocal Rank Fusion) hybrid-search pattern requires four functions per matchable archetype:
1. `match_<table>_dense(query_embedding, match_count)` — vector similarity.
2. `match_<table>_sparse(query_text, match_count)` — full-text or keyword.
3. `match_<table>_rrf(query_embedding, query_text, match_count, k)` — fusion at rank `k=60` (RRF default).
4. `match_<table>_metadata(...)` — structured filters merged in via discriminator.

The `k=60` constant is the published RRF default (Cormack et al. 2009); changing it requires a comment with the recall/precision benchmark that justified the change.

Every new matchable archetype (post-Phase 1) must ship with all four functions in the same migration. No "we'll add hybrid search later."

## §B.12 Comments

Every table and non-obvious column gets a `comment on …` statement in the migration that creates it. Comments survive `pg_dump` and surface in tools like Supabase Studio, DBeaver, and `\d+` in psql.

**DO THIS:**
```sql
comment on table  cost_sources                 is 'Provenance-tagged unit cost rows. Primary tier = RSMeans Data Online; derived = builder uploads; estimated = LLM-extracted.';
comment on column cost_sources.confidence_tier is 'Drives BidLineItem.confidence weighting in lib/cost-data/_range.ts (currently TS-side; planned move to lib/cost_data/_range.py per polyglot recommendation).';
comment on column cost_sources.cci_multiplier  is 'RSMeans City Cost Index multiplier. 1.0000 = national baseline; high-cost metros ~1.20-1.30, rural ~0.80.';
```

`comment on column` is also where you record:
- Cross-file consumers (`lib/cost-data/_range.ts applies this in ...`).
- Range constraints not enforceable as CHECK (e.g., "should not exceed 1.5 in practice but no constraint to allow outliers").
- Migration history ("renamed from `tier` in migration 008").

## §B.13 Mechanical Enforcement

| Tool | Configuration | What it catches |
|---|---|---|
| **`sqlfluff`** | dialect: `postgres`, rules: `aliasing.length`, `convention.casting_style`, `convention.terminator`, `references.keywords`, `structure.column_order` | Style, keyword reserved-word misuse, casting style |
| **`pg_query_validate`** (CI) | `pg_query` parse against the target Postgres version | Syntax errors before they hit prod |
| **Migration linter** (`squawk`) | Default ruleset minus `prefer-text-field` (we allow `varchar(n)` for currency) | Locks taken during migration, dangerous `ALTER`s |
| **Schema diff** (`migra` or `supabase db diff`) | Run against `main` before merging | Prevents drift between migration files and live schema |
| **`comment on` audit** | Custom script: every `create table` / `create column` in a migration must be accompanied by a `comment on` within ±30 lines | §B.12 enforcement |

CI gate: `sqlfluff lint` + `squawk` + schema-diff must all pass before any migration merges. A migration without a `comment on` on the new objects is rejected.


---

# Annex §C — Rust

> **Applies to:** `.rs` source files in any Rust crate. Pre-populated for the planned bid-commitment signing service.
> **Inherits:** §1, §2, §4 (Scope), §5 (Comments), §8 (Testing concepts), §9 (Deps), §10 (Multi-Agent), §11 (Generated Assets).
> **Authoritative external references:** The Rust Book, Rust API Guidelines (rust-lang.github.io/api-guidelines), `clippy` lint documentation, `rustsec` advisories.
> **Edition:** 2024 (or latest stable). MSRV (Minimum Supported Rust Version) pinned in `rust-toolchain.toml`.

## §C.1 `#![forbid(unsafe_code)]` at every crate root

Application crates set `#![forbid(unsafe_code)]` at the crate root. `unsafe` is permitted only in vetted FFI crates and in performance-critical libraries that justify it with safety comments.

```rust
// src/lib.rs
#![forbid(unsafe_code)]
#![warn(clippy::pedantic, clippy::nursery)]
#![allow(clippy::module_name_repetitions)]  // common false positive
```

The signing service in particular MUST forbid `unsafe` — its threat model assumes a hostile network and a trusted-but-bounded computation; reaching for `unsafe` invalidates that assumption.

## §C.2 `Result<T, E>` over `panic!`; no `unwrap()` in production

- `unwrap()` and `expect()` are forbidden in non-test code paths except where the invariant is proven at compile time (e.g., `Regex::new(LITERAL).unwrap()` where `LITERAL` is checked by a `const _: () = …` assert).
- Every fallible operation returns `Result<T, E>`.
- `panic!` is reserved for programmer errors (broken invariants), never for input errors.

**DO THIS:**
```rust
pub fn sign_commitment(input: &CommitmentInput) -> Result<SignedCommitment, SignError> {
    let key = load_signing_key().map_err(SignError::KeyLoad)?;
    let signature = key.sign(input.canonical_bytes()?);
    Ok(SignedCommitment { input: input.clone(), signature })
}
```

**NOT THIS:**
```rust
pub fn sign_commitment(input: &CommitmentInput) -> SignedCommitment {
    let key = load_signing_key().unwrap();       // panics in prod on rotation
    SignedCommitment { input: input.clone(), signature: key.sign(input.canonical_bytes().unwrap()) }
}
```

Allowed `unwrap()` sites: tests (`#[cfg(test)]`), `build.rs`, examples, `main()` setup that loads required config and exits immediately on failure (and even there, prefer `?` + `anyhow::Result<()>` as the return type of `main`).

## §C.3 `thiserror` for libraries, `anyhow` for applications

- **Library crates** (anything published or imported by multiple binaries): define explicit error enums with `thiserror::Error`. Errors are part of the public API.
- **Binary crates** (services, CLI tools): use `anyhow::Result` for top-level error propagation; wrap library errors with `.context("...")` at the boundary where they enter the binary.
- Never `Box<dyn Error>` — it loses the error type and prevents pattern matching downstream.

**DO THIS** (library):
```rust
#[derive(Debug, thiserror::Error)]
pub enum SignError {
    #[error("failed to load signing key: {0}")]
    KeyLoad(#[source] std::io::Error),

    #[error("commitment payload exceeds {limit} bytes (got {actual})")]
    PayloadTooLarge { limit: usize, actual: usize },

    #[error("invalid commitment payload: {reason}")]
    InvalidPayload { reason: &'static str },
}
```

**DO THIS** (binary):
```rust
async fn handle_sign(State(svc): State<Arc<SigningService>>, Json(req): Json<SignRequest>)
    -> Result<Json<SignedCommitment>, AppError>
{
    let signed = svc.sign_commitment(&req.into_input()?)
        .context("signing /commitments request")?;   // anyhow context
    Ok(Json(signed))
}
```

## §C.4 Newtype pattern over bare primitives

Domain primitives are wrapped in newtype structs. This is the Rust analog of §13.4 (dataclasses for structured state) and prevents argument-order bugs at compile time.

**DO THIS:**
```rust
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, serde::Serialize, serde::Deserialize)]
pub struct ProjectId(pub Uuid);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, serde::Serialize, serde::Deserialize)]
pub struct CommitmentId(pub Uuid);

pub fn sign_for(project: ProjectId, commitment: CommitmentId) -> SignedCommitment { /* ... */ }
// Caller cannot accidentally swap arguments — they're distinct types.
```

**NOT THIS:**
```rust
pub fn sign_for(project: Uuid, commitment: Uuid) -> SignedCommitment { /* ... */ }
// sign_for(commitment_id, project_id) compiles silently
```

Add `derive(Display)` or implement `fmt::Display` for newtypes that appear in log lines. Mark newtypes wrapping secrets (signing keys, tokens) as `#[derive(Zeroize, ZeroizeOnDrop)]` and do NOT derive `Debug` automatically — use a manual impl that prints `"<redacted>"`.

## §C.5 Exhaustive `match`; no `if let` chains for state machines

State machines use `enum` with variant data; transitions are `match` expressions. The compiler enforces exhaustiveness.

```rust
pub enum BidCommitmentState {
    Pending  { commitment_id: CommitmentId, created_at: DateTime<Utc> },
    Signed   { commitment_id: CommitmentId, signature: Signature, signed_at: DateTime<Utc> },
    Expired  { commitment_id: CommitmentId, expired_at: DateTime<Utc> },
    Revoked  { commitment_id: CommitmentId, revoked_at: DateTime<Utc>, reason: RevokeReason },
}

impl BidCommitmentState {
    pub fn can_sign(&self) -> bool {
        matches!(self, Self::Pending { .. })
    }

    pub fn transition(self, event: BidEvent) -> Result<Self, InvalidTransition> {
        match (self, event) {
            (Self::Pending { commitment_id, .. }, BidEvent::Sign { signature }) => {
                Ok(Self::Signed { commitment_id, signature, signed_at: Utc::now() })
            }
            (state, event) => Err(InvalidTransition { state, event }),
        }
    }
}
```

Forbidden: `if let Some(...) = ... else if let Some(...) = ... else { ... }` chains that hide an implicit state machine. Refactor into an explicit `enum` + `match`.


## §C.6 Traits are interfaces; don't inherit data

Rust traits express behavior contracts — the analog of Python `Protocol` (§7.6) and TypeScript discriminated-union dispatch (§A.4). They have no fields and no inheritance of data.

**DO THIS:**
```rust
pub trait EmbeddingProvider: Send + Sync {
    async fn embed(&self, texts: &[String]) -> Result<Vec<Vec<f32>>, EmbedError>;
}

pub struct VoyageEmbeddings { client: VoyageClient }
impl EmbeddingProvider for VoyageEmbeddings { /* ... */ }

pub struct OpenAIEmbeddings { client: OpenAIClient }
impl EmbeddingProvider for OpenAIEmbeddings { /* ... */ }
```

**NOT THIS** — using traits as a sneaky inheritance system with `Self`-typed fields and helper methods that assume a field layout.

## §C.7 `serde` with `deny_unknown_fields` on external input

Every struct deserialized from external input (HTTP body, file on disk, message queue) carries `#[serde(deny_unknown_fields)]`. Silent acceptance of unknown fields is the #1 source of "but the schema migrated and nothing broke" bugs.

```rust
#[derive(Debug, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SignRequest {
    pub project_id: ProjectId,
    pub commitment_id: CommitmentId,
    pub payload: Vec<u8>,
}
```

For optional forward-compatibility (intentionally accepting unknown fields from a newer producer), use `#[serde(default)]` on the additive field and document the version it appeared in.

## §C.8 `cargo deny` and `cargo audit` in CI

Supply-chain parity with the npm/pip rules in §D:

- **`cargo deny check`** runs on every PR with a `deny.toml` that:
  - Bans crates with known vulnerabilities (`advisories` section).
  - Bans dual-licensed crates with incompatible terms (`licenses` section: allow `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `Unicode-DFS-2016`; deny `GPL-*`, `AGPL-*`).
  - Bans crates with multiple major versions in the dependency graph (`bans.multiple-versions: deny` with explicit `skip` list).
- **`cargo audit`** runs nightly against `rustsec.org`.
- **`cargo update`** in a PR requires a comment explaining why each updated crate version is being pulled in (especially for crypto crates).

## §C.9 `async fn` in traits: pick a strategy

Rust 1.75+ supports `async fn` in traits directly (RPIT — return-position `impl Trait`). For traits exported across crate boundaries or used as trait objects, use `async-trait`. Document which strategy each trait uses.

**DO THIS** (internal trait, no `dyn`):
```rust
pub trait Repository: Send + Sync {
    async fn save(&self, c: &SignedCommitment) -> Result<(), RepoError>;
}
```

**DO THIS** (public or `dyn`-able trait):
```rust
#[async_trait::async_trait]
pub trait Repository: Send + Sync {
    async fn save(&self, c: &SignedCommitment) -> Result<(), RepoError>;
}
```

Mixing the two strategies in the same crate without documentation is a code-review reject.

## §C.10 `tokio::spawn` discipline

Every `tokio::spawn` call either:
1. Stores the returned `JoinHandle` and awaits/aborts it deterministically, OR
2. Carries an inline comment explaining the fire-and-forget intent and what happens if the task panics (panics in spawned tasks are silent by default — they go to the global unwind hook, not to the spawner).

**DO THIS:**
```rust
let audit_handle = tokio::spawn(async move {
    audit_log.append(event).await
});
// ... later
audit_handle.await.context("audit log task")??;
```

**NOT THIS:**
```rust
tokio::spawn(async move { audit_log.append(event).await; });
// ^ if append fails, the error is lost; no panic shows up in metrics
```

Use `tokio::task::JoinSet` for groups of related spawned tasks (gives bulk-await and bulk-abort semantics).

## §C.11 Cryptographic crate allowlist

For the signing service and any future crypto work, only crates from this allowlist are permitted:

| Purpose | Allowed crates | Forbidden / rationale |
|---|---|---|
| Symmetric AEAD | `ring`, `aes-gcm` (RustCrypto, audited) | Roll-your-own; `openssl` bindings (cgo-style FFI surface) |
| Ed25519 / signing | `ring`, `ed25519-dalek` (v2.x with `pkcs8` feature) | `ed25519-dalek` v1.x (depends on outdated `curve25519-dalek`) |
| TLS | `rustls` + `tokio-rustls` | `native-tls`, `openssl` |
| Hashing (non-password) | `ring`, `sha2` | `md5`, `sha1` (broken), custom impls |
| Password hashing | `argon2`, `scrypt` | `bcrypt` (legacy only), `md5`/`sha2`-of-password |
| HMAC | `ring`, `hmac` (RustCrypto) | Custom HMAC |
| Random | `rand_core` + a CSPRNG backend (`rand_chacha`, `OsRng`) | `rand::thread_rng()` for crypto (use `OsRng`) |
| JWT | `jsonwebtoken` with `EdDSA` only | `RS256` HMAC families without explicit threat-model approval |

Adding a crate outside this list requires an architecture review and a comment in `Cargo.toml` linking to the approval.

## §C.12 `clippy::pedantic` baseline

The crate root sets:
```rust
#![warn(clippy::pedantic, clippy::nursery, clippy::cargo)]
```

Opt-outs for false-positive lints are placed at the crate root with inline justifications:
```rust
#![allow(clippy::module_name_repetitions)]   // common false positive in idiomatic Rust
#![allow(clippy::missing_errors_doc)]        // thiserror messages document the errors
```

Per-function `#[allow(...)]` requires a one-line comment explaining why the lint doesn't apply.

## §C.13 Mechanical Enforcement

| Tool | Configuration | What it catches |
|---|---|---|
| **`cargo fmt --check`** | `rustfmt.toml` with `edition = "2024"`, `max_width = 100` | Style |
| **`cargo clippy -- -D warnings`** | `clippy::pedantic` + `clippy::nursery` | Code smells, idiom violations |
| **`cargo deny check`** | `deny.toml` with advisory/license/bans config (§C.8) | Supply chain |
| **`cargo audit`** | RustSec advisory DB | Known CVEs |
| **`cargo test --all-features`** | `nextest` runner; coverage via `cargo llvm-cov` | Tests |
| **`cargo machete`** (or `cargo udeps`) | Default | Unused dependencies (catches dep bloat) |
| **`cargo semver-checks`** (libraries only) | Default | Accidental breaking changes |
| **MSRV verification** | `cargo msrv verify` against `rust-toolchain.toml` | Code that requires a newer Rust than declared |

CI gate: `fmt --check` + `clippy -D warnings` + `deny check` + `audit` + `test` must all pass before merge. The signing service has an additional gate: **fuzz testing** via `cargo fuzz` on every input-parsing boundary (`SignRequest::deserialize`, `CommitmentInput::canonical_bytes`, etc.) — a minimum of 30 seconds per fuzz target per PR (longer nightly runs).


---

# Annex §D — Configuration & Tooling

> **Applies to:** all configuration files (`package.json`, `tsconfig.json`, `next.config.ts`, `supabase/config.toml`, `pyproject.toml`, `Cargo.toml`, `rust-toolchain.toml`, `.env.example`, GitHub Actions YAML, ESLint flat configs).
> **Inherits:** §1, §2, §9 (Deps), §11 (Generated Assets).
> **Pin discipline:** the difference between a reproducible build and a 3am incident.

## §D.1 `package.json` and pinning

- **Exact-pin** (no `^`, no `~`, no range) for any dependency with a native build step or a known supply-chain history: `canvas`, `pdfjs-dist`, `prebuild-install`, `sharp`, `node-gyp` consumers.
- **Caret-pin** (`^x.y.z`) for pure-TS / pure-JS dependencies that follow semver responsibly.
- **No `latest`** ever. No `*`. No `git+ssh://` without a commit pin.
- **No `postinstall` scripts** in this project's `package.json`. If a dependency has one, document it in `package.json` `"sendbid": { "approvedPostinstall": ["canvas"] }` and review on every bump.
- Run `npm install --save-exact` for new deps; let caret expansion happen only after an explicit `npm install <pkg>@^x.y.z` decision.

## §D.2 `tsconfig.json`

See §A.1 for the required compiler flags. Additional rules at the config level:
- One **root `tsconfig.json`** + per-package extends if monorepo.
- **`paths` aliases** (`"@/*": ["./*"]`) are allowed but require the matching `vitest.config.ts` / `jest.config.ts` mirror.
- **No `compilerOptions.allowJs`** in production code (cross-ref §E.1).
- **No `experimentalDecorators`** unless a specific framework requires it (e.g., NestJS — we don't use it).

## §D.3 `next.config.ts`

- Use the `.ts` variant, not `.mjs` / `.js`. Next.js 16 supports it natively.
- **No `experimental.*` flags** without an inline comment linking to the Next.js issue and an expiry date for re-evaluation.
- **CSP headers in `headers()`**, not just middleware. The middleware adds the nonce; `headers()` supplies the static directives.
- **`images.remotePatterns`** with explicit hostname + pathname allowlist. Never `images.domains` (deprecated) and never `**` wildcards.
- **`output: 'standalone'`** for deploys that don't run `next start` from the source tree (Docker, Fly.io, container deploys).
- **No `webpack` config overrides** unless they replace a Next.js limitation that has no upstream fix; cite the issue.

## §D.4 `supabase/config.toml`

- This file is **local-development only**. Never commit production project refs, anon keys, or service-role keys.
- `project_id` may be the slug of the local stack; the **production** `project_id` lives in `.env.local` or a secret manager.
- Migrations apply via `supabase db push` (CI/CD) — never via Studio UI in production. The migration files in `supabase/migrations/` are the source of truth (§B.1, §11).

## §D.5 `.env.example` is the schema of truth

Every environment variable used by the application appears in `.env.example` with:
1. A placeholder value or a comment indicating the expected format.
2. A one-line comment naming the consumer module.
3. A `# SECRET:` prefix on lines that hold credentials (never commit real values).

**DO THIS:**
```bash
# Anthropic API key for Claude Vision + tool-use.
# Consumer: lib/llm/anthropic.ts (planned: backend/llm/anthropic.py)
ANTHROPIC_API_KEY=sk-ant-...                    # SECRET

# Supabase project URL (public; safe to expose).
NEXT_PUBLIC_SUPABASE_URL=https://abc.supabase.co

# Supabase service-role key (server-only, never exposed to client).
SUPABASE_SERVICE_ROLE_KEY=eyJhbGc...            # SECRET
```

A new env var that doesn't appear in `.env.example` blocks the PR. Production secrets are managed in the deployment platform (Vercel/Fly.io/AWS Secrets Manager), never in `.env.local` checked into git.

`NEXT_PUBLIC_*` prefix is the bright line: anything without the prefix is server-only and **MUST** be unreachable from client components (§A.7).

## §D.6 CI lockfile integrity

- CI uses **`npm ci`**, never `npm install`. `npm ci` fails when `package-lock.json` is out of sync with `package.json`.
- The CI job has **no write access** to `package-lock.json` — drift triggers a failed build, not a silent in-place update.
- Lockfile diffs in PRs are reviewed line-by-line. A single-package update should not cascade into 200 transitive bumps without explanation.
- `npm audit --audit-level=high` is a CI gate (with documented exceptions for known-non-exploitable advisories in dev dependencies).
- `socket.dev` (or equivalent) reviews every new dep before it merges. A new dep without a Socket review is a PR rejection.

## §D.7 `pyproject.toml` and `uv.lock` (future Python backend)

- Use **`uv`** as the package manager. `requirements.txt` is forbidden for new code (`uv pip compile` generates a lockfile if a `requirements.txt` is needed for legacy tooling).
- `pyproject.toml` declares dependencies under `[project.dependencies]` (runtime) and `[project.optional-dependencies]` (extras like `dev`, `test`).
- **Pin minor versions** (`>=1.2,<1.3`) for libraries; **pin exact versions** (`==1.2.3`) for CLI tools and security-sensitive deps (`anthropic`, `cryptography`, `requests`/`httpx`).
- `uv.lock` is committed; the CI uses `uv sync --frozen`.
- `[tool.ruff]` and `[tool.mypy]` configs live in `pyproject.toml` (no separate `setup.cfg` / `mypy.ini`).
- `mypy --strict` is the default; per-module relaxations require a `[tool.mypy.overrides]` block with a comment.

## §D.8 `Cargo.toml` and `Cargo.lock` (future Rust signing service)

- **Workspace layout** for multi-crate projects: root `Cargo.toml` declares `[workspace]` and the binary; library crates live in `crates/<name>/`.
- `Cargo.lock` is **committed** for binaries (signing service) and **gitignored** for libraries (per Rust convention).
- `[profile.release]` settings:
  ```toml
  [profile.release]
  lto = "fat"
  codegen-units = 1
  strip = "symbols"
  panic = "abort"
  ```
- **`rust-toolchain.toml`** pins the Rust version: `channel = "1.84.0"` (or whatever the current MSRV is). CI uses this file, not a hardcoded version.
- **Feature flags**: every optional feature has an inline comment in `Cargo.toml` explaining what enabling it costs (compile time, binary size, dependency surface).

## §D.9 GitHub Actions

- YAML is allowed only for CI workflow files (`.github/workflows/*.yml`).
- Every workflow pins action versions by **commit SHA**, not by tag: `uses: actions/checkout@a5ac7e5...` not `@v4`. Tags are mutable; SHAs are not.
- Secret usage in workflows is logged: every `${{ secrets.X }}` reference appears in a comment block at the top of the workflow listing which secrets it reads.
- `permissions:` is set to the minimum required at both the workflow and job level (default-deny via `permissions: {}` at workflow root, then opt-in per job).

## §D.10 Mechanical Enforcement

| Tool | Configuration | What it catches |
|---|---|---|
| **`npm ci`** in CI | n/a | Lockfile drift |
| **`npm audit --audit-level=high`** | n/a | Known CVEs |
| **`socket.dev`** PR checks | Project policy + risk thresholds | Behavioral analysis of new deps |
| **`taplo fmt --check`** | `taplo.toml` | TOML formatting (`Cargo.toml`, `pyproject.toml`, `supabase/config.toml`) |
| **`dotenv-linter`** | `--skip QuoteCharacter,UnorderedKey` | `.env.example` syntax + missing trailing newline |
| **`actionlint`** | Default | GitHub Actions YAML syntax + common mistakes |
| **`gitleaks`** (pre-commit + CI) | Default config + custom rules for project-specific secret formats | Committed secrets |
| **Custom: env-var audit** | Script that diffs `.env.example` keys against `process.env.*` / `os.getenv(...)` references in source | Undeclared env vars |

CI gate: all of the above must pass on every PR. `gitleaks` blocks the merge on any committed secret (no exceptions; a leaked secret is rotated, not whitelisted).


---

# Annex §E — Forbidden Languages & Formats

> **Applies to:** all source trees under repository control.
> **Inherits:** §1, §2, §9.
> **Purpose:** make the language and format inventory explicit so a new contributor (or agent) cannot quietly introduce a sixth language.

## §E.1 No untyped JavaScript in source directories

**Forbidden file extensions** in `schemas/`, `services/`, `lib/`, `app/`, `scripts/`, `backend/` (planned), `signing-service/` (planned):
- `.js`, `.jsx` (untyped JavaScript)
- `.mjs`, `.cjs` for application code (allowed only as bundler shims with a comment)

**Allowed** at the repository root or in dedicated tool directories:
- `next.config.ts` (TypeScript variant; `next.config.js` is forbidden — see §D.3)
- `postcss.config.js` / `tailwind.config.js` — allowed only if the tool genuinely doesn't accept TypeScript; otherwise convert to `.ts`.
- Test-fixture data files (`.js` files that are intentionally minimal JS for snapshot fixtures) — these must live under `__fixtures__/` or `tests/fixtures/`.

Rationale: every untyped JS file is a hole in §A.1–§A.3. The TS compiler can be told to accept `.js` (`allowJs: true`) but doing so converts every consumer of that JS into an implicit `any`. We reject the trade.

## §E.2 No YAML for application configuration

YAML is the format with the most parser-ambiguity footguns in widespread use (the Norway problem, indentation-significant types, anchor injection). It is permitted only where the consuming tool requires it:

**Allowed:**
- `.github/workflows/*.yml` — GitHub Actions accepts only YAML.
- Kubernetes manifests, if introduced (no current plan).
- `docker-compose.yml`, if introduced.

**Forbidden:**
- Application config files in YAML. Use **TOML** (`Cargo.toml`, `pyproject.toml`, `supabase/config.toml`) or **`.env`** files.
- Domain data in YAML. Use JSON or JSONL for data interchange.

## §E.3 No shell scripts over 50 LOC

Shell (bash, zsh, sh) is permitted for trivial automation (≤50 LOC, no nested control flow, no array manipulation). Anything more complex moves to a typed language:
- **Python** (`uv run scripts/foo.py`) for cross-platform tooling.
- **TypeScript** (`tsx scripts/foo.ts`) for tooling that consumes app types.
- **Rust** (`cargo run --bin xtask -- foo`) for tooling that must be fast and portable.

Existing shell scripts that exceed 50 LOC are flagged in code review with a TODO to port. New shell scripts that exceed the limit are rejected.

`set -euo pipefail` is required at the top of every shell script — silent partial failures are a §10.2 violation.

## §E.4 No CSS-in-JS for production styles

Tailwind v4 via `@theme` in `app/globals.css` is the styling system. Styled-components, Emotion, vanilla-extract, and any runtime CSS-in-JS library are forbidden. They:
- Force client-side rendering of components that could be RSC.
- Add a runtime cost on every render.
- Make CSP nonces harder to manage.

CSS Modules (`*.module.css`) are allowed for one-off cases where Tailwind utility classes are insufficient — but the bar is high. Document the use case in a comment.

## §E.5 No hand-rolled HTTP clients

Use `fetch` (RSC + browser), `@supabase/supabase-js`, or the official Anthropic / Voyage SDKs. Do not introduce `axios`, `superagent`, `got`, `node-fetch` (deprecated), or hand-rolled `http` module wrappers.

Rationale: every HTTP client is a supply-chain surface and a retry/timeout policy decision. We pick one per ecosystem and stick to it.

## §E.6 No new monorepo tooling without approval

This repo is a single-package application. If a monorepo split is proposed, the introduction of `nx`, `turborepo`, `pnpm` workspaces, `lerna`, or any equivalent requires architecture approval — they reshape every other tool in this annex (lint configs, lockfiles, CI workflows).


