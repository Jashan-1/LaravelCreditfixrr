<?php

use Illuminate\Support\Facades\Route;
use Modules\SLetterApi\Http\Controllers\SLetterApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('sletterapis', SLetterApiController::class)->names('sletterapi');
});
