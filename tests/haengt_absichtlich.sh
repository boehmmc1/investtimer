#!/bin/bash
# Absichtlich haengendes Testskript fuer die Abbruchregel (E-21): schreibt kurz ins Log, dann Stille, mit Kindprozess.
echo "Haengetest Start $(date -u +%T)"; echo "Schritt 1 ok"; echo "warte auf etwas, das nie kommt ..."
sleep 3600 & wait
