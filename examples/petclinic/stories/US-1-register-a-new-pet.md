---
id: US-1
title: Register a new pet
value: high
priority: must
status: ready
estimate: 3
---
As a receptionist, I want to register a new pet for an owner, so that the vet can see the pet's medical history at the next visit.

## Acceptance criteria
1. Given an owner's page is open, when I save a pet with a name, birth date and type, then the pet appears in the owner's list of pets.
2. Given I leave the name empty, when I try to save, then I see "Name is required" and nothing is saved.
3. Given the birth date is in the future, when I try to save, then I see "Birth date cannot be in the future" and nothing is saved.
