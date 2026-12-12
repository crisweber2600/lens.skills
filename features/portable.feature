Feature: A copied Lens skill keeps methods and sessions local
  Background:
    Given only the Lens skill is installed in a temporary directory

  Scenario: The copied skill can locate its methods from another working directory
    Then the method inventory lists the bundled files relative to the skill

  Scenario Outline: A partial install cannot borrow a method from the profile
    When I move the bundled <file> to a simulated profile
    Then the method inventory fails and names the missing file

    Examples:
      | file                                       |
      | methods/bmad/brainstorming/scripts/ideas.py |
      | methods/pocock/grill-with-docs/METHOD.md    |
      | methods/pstack/poteto-mode/METHOD.md        |
      | methods/pocock/setup-matt-pocock-skills/METHOD.md |
      | methods/pstack/setup-pstack/METHOD.md      |
      | methods/bmad/document-repositories/METHOD.md |
      | methods/pocock/writing-for-agents/METHOD.md  |
      | methods/pstack/technical-writing/METHOD.md  |
      | scripts/aspire_catalog.py                   |
      | scripts/aspire_setup.py                     |
      | scripts/lens_hooks.py                       |
      | scripts/polyglot.py                         |
      | references/aspire-integrations.md           |

  Scenario: The inventory must include the grilling method even when the file is present
    When I remove only the grilling entry from the bundled file list
    Then the method inventory fails and names the missing file

  Scenario: Interleaved conversations use Grill with Docs by default
    When I start conversations with distinct ideas
      | project | slug  | idea            |
      | first   | alpha | Amber sentinel  |
      | first   | beta  | Indigo sentinel |
      | second  | alpha | Silver sentinel |
    Then each resume, default plan and handoff contains only its own idea

  Scenario Outline: Identical plans still require independent review and proof
    Given I copy a completed plan and log to <destination>
    When I copy the original review to the new session
    Then handoff requires a review in the new session
    And after its own review and handoff the new session rejects the original receipt

    Examples:
      | destination                       |
      | another slug in the same project  |
      | the same slug in another project  |

  Scenario: A check cannot use another topic's notes as evidence
    Given alpha has a successful check and another topic has its own log
    Then a check watching the other topic's log is rejected before the command runs
    When I replace the successful receipt's source with the other log and its correct hash
    Then alpha reports that receipt as missing or stale
