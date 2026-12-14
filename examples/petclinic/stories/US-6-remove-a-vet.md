---
id: US-6
title: Remove a vet who left the clinic
value: high
priority: must
status: ready
estimate: 2
---
As a clinic manager, I want to remove a veterinarian who no longer works at the clinic, so that receptionists cannot book visits with them.

## Acceptance criteria
1. Given the list of vets, when I delete a vet, then the vet no longer appears in the list.
2. Given a vet has future visits, when I try to delete them, then I see "This vet has upcoming visits" and the vet is not deleted.
