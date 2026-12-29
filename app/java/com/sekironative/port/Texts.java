package com.sekironative.port;

import android.content.Context;

/** Interface texts in the language picked on the first screen. */
final class Texts {
    static final String[] CODES = {"PT", "ES", "EN"};
    static final String[] PLAY = {"JOGAR", "JUGAR", "PLAY"};
    static final String[] FOLDER = {"SELECIONAR PASTA", "ELEGIR CARPETA", "SELECT FOLDER"};
    static final String[] FOUND = {"Jogo encontrado", "Juego encontrado", "Game found"};
    static final String[] OLD_APP = {
        "O app antigo ainda esta instalado e e mais lento. Remover?\n\nO jogo e os saves ficam na pasta Sekiro.",
        "La app antigua sigue instalada y es mas lenta. Quitarla?\n\nEl juego y las partidas quedan en la carpeta Sekiro.",
        "The old app is still installed and is slower. Remove it?\n\nThe game and saves stay in the Sekiro folder."};
    static final String[] REMOVE = {"REMOVER", "QUITAR", "REMOVE"};
    static final String[] LATER = {"AGORA NAO", "AHORA NO", "NOT NOW"};
    static final String[] MISSING = {
        "sekiro.exe nao encontrado na pasta Sekiro",
        "No se encontro sekiro.exe en la carpeta Sekiro",
        "sekiro.exe not found in the Sekiro folder"};
    static final String[] WRONG_VERSION = {
        "Versao do jogo diferente: e preciso a 1.06 da Steam",
        "Version distinta: se necesita la 1.06 de Steam",
        "Different game version: Steam 1.06 is required"};
    static final String[] WRONG_FOLDER = {
        "O jogo so le de Armazenamento interno/Sekiro",
        "El juego solo lee de Almacenamiento interno/Sekiro",
        "The game only reads from Internal storage/Sekiro"};
    static final String[] ALLOW = {
        "Ative o acesso a todos os arquivos e volte",
        "Activa el acceso a todos los archivos y vuelve",
        "Allow access to all files, then come back"};
    static final String[] SEARCHING = {"Procurando o jogo...", "Buscando el juego...", "Looking for the game..."};
    static final String[] NOT_THERE = {
        "O sekiro.exe precisa estar em Armazenamento interno/Sekiro.",
        "sekiro.exe tiene que estar en Almacenamiento interno/Sekiro.",
        "sekiro.exe has to be in Internal storage/Sekiro."};
    static final String[] FOUND_AT = {
        "Achei o jogo nesta pasta. Mova o conteudo dela para Sekiro:",
        "El juego esta en esta carpeta. Mueve su contenido a Sekiro:",
        "The game is in this folder. Move its contents to Sekiro:"};
    static final String[] INCOMPLETE = {
        "Copia incompleta. Faltam na pasta do jogo:",
        "Copia incompleta. Faltan en la carpeta del juego:",
        "Incomplete copy. Missing from the game folder:"};
    static final String[] CLOSE = {"FECHAR", "CERRAR", "CLOSE"};
    static final String[] LOCATED = {"jogo localizado", "juego localizado", "game located"};
    static final String[] NOT_LOCATED = {"jogo nao localizado", "juego no localizado", "game not located"};
    static final String[][] CHEATS = {
        CheatMemory.NAMES,
        {"Vida infinita", "No morir", "Postura infinita", "Golpe mortal",
            "Objetos infinitos", "Emblemas infinitos", "Resurreccion infinita"},
        {"Infinite health", "No death", "Infinite posture", "One hit kill",
            "Infinite items", "Infinite emblems", "Infinite resurrection"}};

    static int language(Context c) {
        return c.getSharedPreferences("launcher", 0).getInt("language", 0);
    }

    static void setLanguage(Context c, int language) {
        c.getSharedPreferences("launcher", 0).edit().putInt("language", language).apply();
    }
}
