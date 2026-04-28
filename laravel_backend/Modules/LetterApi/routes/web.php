<?php

use Illuminate\Support\Facades\Route;
use Modules\LetterApi\Http\Controllers\LetterApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('letterapis', LetterApiController::class)->names('letterapi');
});
