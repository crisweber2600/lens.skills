Feature: Build the Home Repo wiki during setup

  Background:
    Given a clean Lens installation and isolated local Git checkouts

  Scenario: Document the first repository and keep its review when more repositories are added
    When I approve an empty Home Repo from the installed setup command
    Then setup verifies the wiki landing page with no reviews pending
    When I register a documented checkout for product "Dispatch"
    Then setup writes the repository and product pages with reviews pending
    When I submit a review for an earlier main revision
    And I submit a current review citing a file only in the working tree
    Then the wiki pages and review queue are unchanged
    When I submit the current technical and product reviews with tracked citations
    Then the verified wiki contains the reviewed technical and product documentation
    When I add a second documented checkout for product "Receiving"
    Then setup queues only the added checkout and its product for review
    And the reviewed documentation remains in its original pages
