<?php

use Illuminate\Support\Facades\Route;
use Modules\ImporterApi\Http\Controllers\ImporterApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('importerapis', ImporterApiController::class)->names('importerapi');
});
