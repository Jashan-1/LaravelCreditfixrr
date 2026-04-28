<?php

use Illuminate\Support\Facades\Route;
use Modules\LetterBuilderApi\Http\Controllers\LetterBuilderApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('letterbuilderapis', LetterBuilderApiController::class)->names('letterbuilderapi');
});
