import assert from 'node:assert/strict';
import test from 'node:test';
import { messageBienvenue } from './messageBienvenue.js';

test('personnalise le message avec le nom réel de l’utilisateur', () => {
  assert.equal(
    messageBienvenue({ first_name: 'Kassoum', email: 'kassoum@example.com' }),
    "Bonjour Kassoum, bienvenue sur le logiciel métier d'OREOLE ASSURANCES ! Nous vous souhaitons une excellente journée de travail.",
  );
});

test('utilise le nom d’affichage quand aucun prénom distinct n’est fourni', () => {
  assert.equal(
    messageBienvenue({ name: 'Kassoum Sangare', email: 'kassoum@example.com' }),
    "Bonjour Kassoum Sangare, bienvenue sur le logiciel métier d'OREOLE ASSURANCES ! Nous vous souhaitons une excellente journée de travail.",
  );
});

test('reste générique si aucun nom réel n’est disponible', () => {
  assert.equal(
    messageBienvenue({ name: 'kassoum@example.com', email: 'kassoum@example.com' }),
    "Bonjour, bienvenue sur le logiciel métier d'OREOLE ASSURANCES ! Nous vous souhaitons une excellente journée de travail.",
  );
});
