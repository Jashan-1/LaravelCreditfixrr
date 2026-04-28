<?php

use Illuminate\Support\Facades\Route;
use Modules\FlaggingApi\Http\Controllers\FlaggingApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('flaggingapis', FlaggingApiController::class)->names('flaggingapi');
});
